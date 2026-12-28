"""Browser-driven app sync, independent layouts, offline cache and conflict recovery."""
from pathlib import Path
from playwright.sync_api import sync_playwright
from test_connection_resilience import MOCK
ROOT=Path(__file__).resolve().parents[1]
BRIDGE=r"""
(() => {
 const button=(label,id)=>({label,icon:'◆',ids:[id],image:'',color:'#234567'});
 window.__server={device:'dev-12345678',revision:1,layout:{pages:[{name:'Main',profile:'',buttons:[button('Control A','mute')],hybrid:[button('Hybrid A','next')]}]}};
 window.__layoutOffline=false;
 window.__posts=0;
 const response=(id,code,data)=>setTimeout(()=>window.deskpanelControlResponse(id,code,JSON.stringify(data)),5);
 window.DeskPanelNative={
  control(id,payload){response(id,200,{allowed:true,actions:[{id:'mute',label:'음소거',icon:'♫',pro:false},{id:'next',label:'다음 곡',icon:'⏭',pro:false}],foreground:''});},
  layout(id,revision,device,payload){
   if(window.__layoutOffline){response(id,503,{});return;}
   const s=window.__server;
   if(payload){
     const p=JSON.parse(payload);
     if(p.revision!==s.revision){response(id,409,s);return;}
     s.layout=p.layout;s.revision++;window.__posts++;response(id,200,s);return;
   }
   response(id,200,String(s.revision)===revision&&s.device===device?{device:s.device,revision:s.revision}:s);
  }
 };
})();
"""
def main():
    with sync_playwright() as p:
        b=p.chromium.launch(headless=True,args=["--no-sandbox"])
        page=b.new_page(viewport={"width":844,"height":390})
        page.add_init_script(MOCK)
        page.add_init_script(BRIDGE)
        page.clock.install()
        page.goto((ROOT/"index.html").as_uri())
        page.evaluate("window.deskpanel.setSource('live');window.deskpanel.setView('hybrid')")
        page.clock.run_for(4500)
        assert page.locator(".deck-name").first.inner_text()=="Hybrid A"
        assert "dev-" not in page.locator("#deckMsg").text_content()
        assert "동기화 완료" in page.locator("#deckSyncInfo").text_content()
        assert "dev-" not in page.locator("#deckSyncInfo").text_content()
        assert "dev-12345678 · r1" in page.locator("#deckDiagnostics").text_content()
        assert not page.locator("#pcDiagnosticsPanel").evaluate("(e)=>e.open")
        page.evaluate("window.deskpanel.setView('control')")
        assert page.locator(".deck-name").first.inner_text()=="Control A"
        page.evaluate("window.__server.layout.pages[0].buttons[0].label='PC changed';window.__server.revision++")
        page.clock.run_for(4500)
        assert page.locator(".deck-name").first.inner_text()=="PC changed"
        assert page.locator("#deckEdit,#deckAutoProfile,#deckEditor").count()==0
        page.evaluate("window.deskpanel.setView('hybrid');window.deskpanel.setView('control')")
        page.clock.run_for(4500)
        assert page.evaluate("window.__posts")==0
        assert page.evaluate("window.__server.layout.pages[0].hybrid[0].label")=="Hybrid A"
        page.evaluate("window.__layoutOffline=true")
        page.clock.run_for(4500)
        assert page.locator(".deck-name").first.inner_text()=="PC changed"
        page.evaluate("window.__server.layout.pages[0].buttons[0].label='PC newer';window.__server.revision++;window.__layoutOffline=false")
        page.clock.run_for(4500)
        assert page.locator(".deck-name").first.inner_text()=="PC newer"
        page.evaluate("window.deskpanel.setSource('sim')")
        page.reload()
        assert page.locator(".deck-name").first.inner_text()=="PC newer"
        print("PASS PC-to-app updates, read-only UI, independent modes and offline cache")
        # Migrate an existing unsent beta.39 layout exactly once (no new edit UI).
        for conflict in (False,True):
            legacy=b.new_page(viewport={"width":844,"height":390})
            legacy.add_init_script(MOCK)
            legacy.add_init_script(BRIDGE+"""
                (()=>{const copy=JSON.parse(JSON.stringify(window.__server.layout));
                copy.pages[0].buttons[0].label='Legacy unsent';
                localStorage.setItem('deskpanel.control.layout.v1',JSON.stringify({...copy,view:'control',page:0,autoProfile:false,sync:{device:'dev-12345678',revision:1,dirty:true}}));})();
            """+("window.__server.revision=2;window.__server.layout.pages[0].buttons[0].label='PC newer';" if conflict else ""))
            legacy.clock.install();legacy.goto((ROOT/"index.html").as_uri())
            legacy.evaluate("window.deskpanel.setSource('live');window.deskpanel.setView('control')")
            legacy.clock.run_for(9000)
            if conflict:
                assert legacy.locator(".deck-name").first.inner_text()=="PC newer"
                assert legacy.evaluate("JSON.parse(localStorage.getItem('deskpanel.control.conflict.v1')).pages[0].buttons[0].label")=="Legacy unsent"
                assert legacy.evaluate("window.__posts")==0
            else:
                assert legacy.evaluate("window.__posts")==1
                assert legacy.evaluate("window.__server.layout.pages[0].buttons[0].label")=="Legacy unsent"
                assert legacy.evaluate("window.__server.layout.auto_profile") is False
            legacy.close()
        print("PASS legacy unsent layout migrates once or preserves conflict without overwriting PC")
        b.close()
if __name__=="__main__":main()
