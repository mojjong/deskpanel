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
        page.evaluate("window.deskpanel.setSource('sim')")
        page.reload()
        assert slot.locator("img[data-auto=true]").get_attribute("src")==AUTO
        print("PASS app icon in FREE/PRO, custom image priority, one fetch and offline cache")
        b.close()
if __name__=="__main__":main()
