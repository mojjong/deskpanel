"""Auto app PNGs render in free mode, preserve PRO overrides, and survive offline."""
import base64
import json
import struct
import zlib
from pathlib import Path
from playwright.sync_api import sync_playwright
from test_connection_resilience import MOCK
from test_layout_sync import BRIDGE
ROOT=Path(__file__).resolve().parents[1]

def png(r,g,b):
    def chunk(tag,data):
        return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data)&0xffffffff)
    raw=b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",2,2,8,6,0,0,0))+chunk(b"IDAT",zlib.compress((b"\0"+bytes((r,g,b,255))*2)*2))+chunk(b"IEND",b"")
    return "data:image/png;base64,"+base64.b64encode(raw).decode()

AUTO=png(10,200,100);CUSTOM=png(240,40,120)
ID="custom_0123456789abcdef";DIGEST="a"*64
EXTRA=r"""
(() => {
 const ID=__ID__,DIGEST=__DIGEST__,AUTO=__AUTO__,CUSTOM=__CUSTOM__;
 const app={label:'Program',icon:'◇',ids:[ID],image:'',color:''};
 const custom={...app,image:CUSTOM};
 const slots=[null,null,null,null,null,null,app];
 window.__server.layout={pages:[{name:'Icons',profile:'',buttons:slots,hybrid:[null,null,null,null,null,null,custom]}]};
 window.__iconCalls=0;window.__approved=false;
 window.__acked=-1;
 const oldLayout=window.DeskPanelNative.layout;
 window.DeskPanelNative.layoutV2=(id,revision,device,payload,applied)=>{if(applied&&device===window.__server.device&&Number(revision)===window.__server.revision)window.__acked=Number(revision);oldLayout(id,revision,device,payload);};
 window.DeskPanelNative.control=(id,payload)=>setTimeout(()=>window.deskpanelControlResponse(id,200,JSON.stringify({device:'dev-12345678',allowed:window.__approved===true,actions:[{id:ID,label:'Program',icon:'◇',pro:false,icon_digest:DIGEST}],foreground:''})),5);
 window.DeskPanelNative.appIcon=(id,action,digest)=>{
  window.__iconCalls++;
  setTimeout(()=>window.deskpanelControlResponse(id,200,JSON.stringify({id:action,digest,image:AUTO})),5);
 };
})();
""".replace("__ID__",json.dumps(ID)).replace("__DIGEST__",json.dumps(DIGEST)).replace("__AUTO__",json.dumps(AUTO)).replace("__CUSTOM__",json.dumps(CUSTOM))

def main():
    with sync_playwright() as p:
        b=p.chromium.launch(headless=True,args=["--no-sandbox"])
        page=b.new_page(viewport={"width":844,"height":390})
        page.add_init_script(MOCK)
        page.add_init_script(BRIDGE+EXTRA)
        page.clock.install()
        page.goto((ROOT/"index.html").as_uri())
        page.evaluate("window.deskpanel.setSource('live');window.deskpanel.setView('control')")
        page.clock.run_for(5000)
        slot=page.locator(".deck-key").nth(6)
        assert slot.locator("img[data-auto=true]").get_attribute("src")==AUTO
        assert slot.is_disabled()
        assert page.evaluate("window.__acked")==1
        page.evaluate("window.__approved=true")
        page.clock.run_for(4500)
        assert slot.is_enabled()
        page.evaluate("window.deskpanel.setPro(false)")
        assert slot.locator("img[data-auto=true]").get_attribute("src")==AUTO
        page.evaluate("window.deskpanel.setPro(true);window.deskpanel.setView('hybrid')")
        assert slot.locator("img").get_attribute("src")==CUSTOM
        assert slot.locator("img[data-auto=true]").count()==0
        page.evaluate("window.deskpanel.setView('control')")
        page.clock.run_for(9000)
        assert page.evaluate("window.__iconCalls")==1
        # The PC supplies all custom appearance settings; night dim preserves image/color.
        assert page.locator("#deckEdit,#deckIconPicker,#deckEditor").count()==0
        page.evaluate("""Object.assign(window.__server.layout.pages[0].buttons[6],{icon_mode:'library',icon_key:'download',icon_tint:'#f87171',icon_scale:'large',color:'#336699'});window.__server.revision++;""")
        page.clock.run_for(4500)
        assert slot.locator('svg[data-library-icon="download"]').count()==1
        assert slot.locator(".deck-icon").evaluate("(e)=>getComputedStyle(e).color")=="rgb(248, 113, 113)"
        page.evaluate("window.deskpanel.setNight('day')")
        def colors():
            return slot.evaluate("(e)=>[getComputedStyle(e).backgroundColor,getComputedStyle(e.querySelector('.deck-icon')).color,getComputedStyle(e).filter]")
        day=colors()
        page.evaluate("window.deskpanel.setNight('night')")
        assert colors()==day
        assert page.locator(".screen").evaluate("(e)=>getComputedStyle(e,'::after').backgroundColor")=="rgba(0, 0, 0, 0.42)"
        page.evaluate("""Object.assign(window.__server.layout.pages[0].buttons[6],{icon_mode:'auto',icon_key:'',icon_tint:'',icon_scale:'normal'});window.__server.revision++;""")
        page.clock.run_for(4500)
        assert slot.locator("img[data-auto=true]").is_visible()
        page.evaluate("window.deskpanel.setView('hybrid')")
        assert slot.locator("img").is_visible() and slot.locator("img").get_attribute("src")==CUSTOM
        page.evaluate("window.deskpanel.setView('control')")
        page.evaluate("""window.__server.layout.pages[0].buttons[8]={label:'Downloads',ids:['custom_1111111111111111'],icon:'◇',icon_mode:'auto'};window.__server.revision++;""")
        page.clock.run_for(4500)
        assert page.locator(".deck-key").nth(8).locator('svg[data-library-icon="download"]').count()==1
        # Settings depend on the mode; the icon license remains accessible.
        # System icons must survive absent action metadata, stale power glyphs,
        # and previous default-glyph settings without replacing deliberate custom art.
        page.evaluate("""const slots=window.__server.layout.pages[0].buttons;
            const names=['이전 데스크톱','다음 데스크톱','새 데스크톱','데스크톱 닫기','작업 보기'];
            const ids=['desktop_left','desktop_right','desktop_create','desktop_close','desktop_view'];
            ids.forEach((id,i)=>slots[i]={label:names[i],ids:[id],icon:i===0?'⏻':i===1?'→':'◇',icon_mode:i===1?'glyph':'auto'});
            window.__server.revision++;""")
        page.clock.run_for(4500)
        for i,key in enumerate(("desktop-prev","desktop-next","desktop-add","desktop-close","desktop-task-view")):
            svg=page.locator(".deck-key").nth(i).locator(f'svg[data-library-icon="{key}"]')
            assert svg.is_visible() and svg.evaluate("(el)=>el.getBBox().width>0 && el.getBBox().height>0")
        page.evaluate("""Object.assign(window.__server.layout.pages[0].buttons[0],{icon_mode:'library',icon_key:'star'});window.__server.revision++;""")
        page.clock.run_for(4500)
        assert page.locator(".deck-key").nth(0).locator('svg[data-library-icon="star"]').is_visible()
        print("PASS five virtual desktop icons, metadata fallback, stale power glyph and explicit custom override")
        page.evaluate("window.deskpanel.openDrawer()")
        assert not page.locator("#gifCard").is_visible() and not page.locator("#fxCard").is_visible()
        assert not page.locator("#resetGifs").is_visible()
        assert page.locator("#clockCard").is_visible() and page.locator("#displayCard").is_visible()
        page.locator("#iconLicense").click()
        assert "ISC License" in page.get_by_role("dialog",name="아이콘 라이선스").inner_text()
        page.get_by_role("dialog",name="아이콘 라이선스").get_by_role("button",name="닫기").click()
        page.evaluate("window.deskpanel.setView('pet')")
        assert page.locator("#gifCard").is_visible() and page.locator("#fxCard").is_visible()
        page.evaluate("window.deskpanel.closeDrawer();window.deskpanel.setView('control')")
        print("PASS PC custom icons and color sync, night dim without color/image changes, mode-specific settings and license")
        page.evaluate("window.deskpanel.setSource('sim')")
        page.reload()
        assert slot.locator("img[data-auto=true]").get_attribute("src")==AUTO
        print("PASS app icon in FREE/PRO, custom image priority, one fetch and offline cache")
        b.close()
if __name__=="__main__":main()
