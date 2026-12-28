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
        # Actual gallery, search, favorites, license, appearance and sync.
        page.locator("#deckEdit").click()
        slot.click()
        page.locator("#deckEditor").get_by_role("button",name="아이콘 모음").click()
        picker=page.locator("#deckIconPicker")
        card=picker.locator(".deck-icon-picker").first
        geometry=card.bounding_box()
        assert abs(geometry["x"]+geometry["width"]/2-422)<4 and abs(geometry["y"]+geometry["height"]/2-195)<4,geometry
        assert "192개" not in picker.inner_text()
        assert picker.locator(".deck-icon-preview-card").is_visible()
        initial=picker.locator(".deck-icon-choice").count()
        page.set_viewport_size({"width":1280,"height":720})
        page.clock.run_for(250)
        assert picker.locator(".deck-icon-choice").count()>=initial
        page.set_viewport_size({"width":844,"height":390})
        page.clock.run_for(250)
        picker.locator("#deckIconSearch").fill("다운로드")
        picker.locator('[data-icon-id="download"]').click()
        picker.get_by_role("button",name="☆ 즐겨찾기").click()
        picker.locator('[data-category="즐겨찾기"]').click()
        assert picker.locator(".deck-icon-choice").count()==1
        picker.get_by_role("button",name="라이선스").click()
        assert "ISC License" in picker.get_by_role("dialog",name="아이콘 라이선스").inner_text()
        picker.get_by_role("dialog",name="아이콘 라이선스").get_by_role("button",name="닫기").click()
        picker.get_by_role("button",name="#f87171").click()
        picker.locator('#deckIconScale [data-size="large"]').click()
        picker.locator("#deckIconApply").click()
        page.locator("#deckEditor").get_by_role("button",name="저장",exact=True).click()
        page.clock.run_for(4500)
        assert slot.locator('svg[data-library-icon="download"]').count()==1
        saved=page.evaluate("window.__server.layout.pages[0].buttons[6]")
        assert saved["icon_key"]=="download" and saved["icon_tint"]=="#f87171" and saved["icon_scale"]=="large",saved
        assert slot.locator(".deck-icon").evaluate("(e)=>getComputedStyle(e).color")=="rgb(248, 113, 113)"
        slot.click()
        page.locator("#deckEditor").get_by_role("button",name="아이콘 모음").click()
        picker.get_by_role("button",name="자동 아이콘",exact=True).click()
        page.locator("#deckEditor").get_by_role("button",name="저장",exact=True).click()
        page.clock.run_for(4500)
        assert slot.locator("img[data-auto=true]").get_attribute("src")==AUTO
        page.locator("#deckEdit").click()
        # A button without an extracted image falls back to its Korean/English name.
        page.evaluate("""window.__server.layout.pages[0].buttons[8]={label:'Downloads',ids:['custom_1111111111111111'],icon:'◇',icon_mode:'auto'};window.__server.revision++;""")
        page.clock.run_for(4500)
        assert page.locator(".deck-key").nth(8).locator('svg[data-library-icon="download"]').count()==1
        print("PASS icon gallery search, favorites, license, tint/size round-trip, automatic/name fallback")
        page.evaluate("window.deskpanel.setSource('sim')")
        page.reload()
        assert slot.locator("img[data-auto=true]").get_attribute("src")==AUTO
        print("PASS app icon in FREE/PRO, custom image priority, one fetch and offline cache")
        b.close()
if __name__=="__main__":main()
