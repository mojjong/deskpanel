"""Real Chromium touch input: swipes page, taps execute once, no swiping in edit/free."""
from pathlib import Path
from playwright.sync_api import sync_playwright
from test_connection_resilience import MOCK
from test_layout_sync import BRIDGE
from test_app_icon_ui import EXTRA
ROOT=Path(__file__).resolve().parents[1]
MORE=r"""
(() => {
 const first=window.__server.layout.pages[0];
 const firstButton={label:'Blue',icon:'★',ids:['custom_0123456789abcdef'],image:'',color:'#336699',icon_mode:'glyph'};
 first.buttons[0]=firstButton;first.hybrid[0]=firstButton;
 const second={label:'Second',icon:'⏻',ids:['next'],image:'',color:'#ffcc33'};
 window.__server.layout.pages.push({name:'Two',profile:'',buttons:[second],hybrid:[second]});
 window.__runs=0;window.__approved=true;
 const old=window.DeskPanelNative.control;
 window.DeskPanelNative.control=(id,payload)=>{if(payload){window.__runs++;setTimeout(()=>window.deskpanelControlResponse(id,200,'{"ok":true}'),5);}else old(id,payload);};
})();
"""
def main():
    with sync_playwright() as p:
        b=p.chromium.launch(headless=True,args=["--no-sandbox"])
        page=b.new_page(viewport={"width":844,"height":390},has_touch=True,is_mobile=True)
        page.add_init_script(MOCK);page.add_init_script(BRIDGE+EXTRA+MORE)
        page.clock.install();page.goto((ROOT/"index.html").as_uri())
        page.evaluate("window.deskpanel.setSource('live');window.deskpanel.setView('hybrid')")
        page.clock.run_for(5000)
        key=page.locator(".deck-key").first
        assert key.locator(".deck-icon").inner_text()=="★"
        assert key.locator("img").count()==0
        assert key.evaluate("e=>getComputedStyle(e).backgroundColor")=="rgb(51, 102, 153)"
        cdp=page.context.new_cdp_session(page)
        def swipe(dx,dy=0):
            box=key.bounding_box();x=box["x"]+box["width"]/2;y=box["y"]+box["height"]/2
            # Start inside the grid, using both directions without leaving the screen.
            if dx<0:
                box=page.locator(".deck-key").nth(1).bounding_box();x=box["x"]+box["width"]/2;y=box["y"]+box["height"]/2
            def send(kind,x=None,y=None):
                cdp.send("Input.dispatchTouchEvent",{"type":kind,"touchPoints":[] if x is None else [{"x":x,"y":y,"id":1}]})
            send("touchStart",x,y)
            for i in range(1,6):send("touchMove",x+dx*i/5,y+dy*i/5)
            send("touchEnd")
            page.clock.run_for(100)
        for mode in ("hybrid","control"):
            page.evaluate("mode=>window.deskpanel.setView(mode)",mode)
            swipe(-110)
            assert page.locator("#deckPages [aria-current=page]").get_attribute("data-index")=="1"
            assert key.evaluate("e=>getComputedStyle(e).backgroundColor")=="rgb(255, 204, 51)"
            assert key.locator('svg[data-deck-glyph="power"] path').count()==1
            assert key.locator('svg[data-deck-glyph="power"]').bounding_box()["width"]>10
            assert key.locator(".deck-icon").inner_text()==""
            swipe(-110)  # last page clamps
            assert page.locator("#deckPages [aria-current=page]").get_attribute("data-index")=="1"
            swipe(110)
            assert page.locator("#deckPages [aria-current=page]").get_attribute("data-index")=="0"
            assert page.evaluate("window.__runs")==0
        # The relocated markers can be tapped without executing a control action.
        assert page.locator("#deckPage,#deckPrev,#deckNext,.deck-toolbar").count()==0
        assert page.locator("#deckPages [data-default=true]").get_attribute("data-index")=="0"
        page.locator("#deckPages button").nth(1).tap()
        assert page.locator("#deckPages [aria-current=page]").get_attribute("data-index")=="1"
        page.locator("#deckPages [data-default=true]").tap()
        assert page.locator("#deckPages [aria-current=page]").get_attribute("data-index")=="0"
        assert page.evaluate("window.__runs")==0
        # A subsequent genuine tap must not be blocked by the prior gesture.
        key.tap();page.clock.run_for(200)
        assert page.evaluate("window.__runs")==1
        assert page.locator("#deckEdit,#deckEditor,#deckAutoProfile").count()==0
        page.evaluate("window.deskpanel.setPro(false)");swipe(-110)
        assert page.locator("#deckPages button").count()==1 and page.locator("#deckPages [aria-current=page][data-default=true]").count()==1
        assert page.evaluate("window.__runs")==1
        print("PASS touch page switching in both modes, bounds, tap safety, colors, glyph override and FREE/read-only gating")
        # New touch session: profile follows foreground, PC disables switching,
        # and long release executes only its secondary action.
        page=b.new_page(viewport={"width":844,"height":390},has_touch=True,is_mobile=True)
        page.add_init_script(MOCK);page.add_init_script(BRIDGE+EXTRA+MORE+"""
        window.__fg='excel.exe';window.__sent=[];window.__closeError=false;
        window.__server.layout.default_page=1;
        window.__server.layout.pages[0].profile='excel.exe';
        window.__server.layout.pages[1].profile='code.exe';
        window.__server.layout.pages[0].hybrid[0].hold_id='next';
        window.DeskPanelNative.control=(id,payload)=>{
          if(payload)window.__sent.push(JSON.parse(payload).actions);
          setTimeout(()=>window.deskpanelControlResponse(id,payload&&window.__closeError?409:200,JSON.stringify(payload?(window.__closeError?{error:'program_not_running'}:['next','close_custom_0123456789abcdef'].includes(JSON.parse(payload).actions[0])?{ok:true,close_requested:1,close_failed:0}:{ok:true}):{allowed:true,device:'dev-12345678',foreground:window.__fg,foreground_enabled:true,actions:[{id:'custom_0123456789abcdef',label:'Blue',auto_close_id:'close_custom_0123456789abcdef'},{id:'close_custom_0123456789abcdef',label:'자동 닫기',automatic:true},{id:'next',label:'다음 곡'}]})),5);
        };
        """)
        page.clock.install();page.goto((ROOT/"index.html").as_uri())
        page.evaluate("window.deskpanel.setSource('live');window.deskpanel.setView('hybrid')")
        page.clock.run_for(5500)
        assert page.locator("#deckPages [aria-current=page]").get_attribute("data-index")=="0"
        assert page.locator("#deckPages [data-default=true]").get_attribute("data-index")=="1"
        assert page.locator("#deckPages [aria-current=page][data-default=true]").count()==0
        page.evaluate("window.__fg='code.exe'");page.clock.run_for(4500)
        assert page.locator("#deckPages [aria-current=page]").get_attribute("data-index")=="1"
        page.evaluate("window.__server.layout.auto_profile=false;window.__server.revision++")
        page.clock.run_for(4500)
        page.evaluate("window.__fg='excel.exe'");page.clock.run_for(4500)
        assert page.locator("#deckPages [aria-current=page]").get_attribute("data-index")=="1"
        page.evaluate("window.__server.layout.auto_profile=true;window.__server.revision++");page.clock.run_for(8500)
        assert page.locator("#deckPages [aria-current=page]").get_attribute("data-index")=="0"
        page.evaluate("window.__fg='explorer.exe'");page.clock.run_for(4500)
        assert page.locator("#deckPages [aria-current=page]").get_attribute("data-index")=="1"
        page.evaluate("window.__fg='excel.exe'");page.clock.run_for(4500)
        assert page.locator("#deckPages [aria-current=page]").get_attribute("data-index")=="0"
        page.evaluate("window.__fg=''");page.clock.run_for(4500)
        assert page.locator("#deckPages [aria-current=page]").get_attribute("data-index")=="1"
        page.evaluate("window.__fg='excel.exe'");page.clock.run_for(4500)
        assert page.locator("#deckPages [aria-current=page]").get_attribute("data-index")=="0"
        key=page.locator(".deck-key").first
        assert key.locator(".deck-hold-indicator").inner_text()=="길게"
        assert key.is_enabled()
        page.evaluate("""window.__touchTrace=[];for(const name of ['touchstart','touchend','touchcancel','click'])document.getElementById('deckGrid').addEventListener(name,e=>window.__touchTrace.push([name,Date.now(),e.defaultPrevented,e.target.closest('.deck-key')?.dataset.hold]),false)""")
        cdp=page.context.new_cdp_session(page)
        box=key.bounding_box();x=box["x"]+box["width"]/2;y=box["y"]+box["height"]/2
        cdp.send("Input.dispatchTouchEvent",{"type":"touchStart","touchPoints":[{"x":x,"y":y,"id":1}]})
        page.clock.run_for(800)
        assert page.evaluate("window.__sent")==[]
        cdp.send("Input.dispatchTouchEvent",{"type":"touchEnd","touchPoints":[]})
        page.clock.run_for(250)
        assert page.evaluate("window.__sent")==[["next"]], page.evaluate("({sent:window.__sent,trace:window.__touchTrace,msg:document.getElementById('deckMsg').textContent})")
        assert "닫기 요청 전송" in page.locator("#deckMsg").inner_text()
        key.tap();page.clock.run_for(250)
        assert page.evaluate("window.__sent")==[["next"],["custom_0123456789abcdef"]]
        page.evaluate("window.__closeError=true")
        cdp.send("Input.dispatchTouchEvent",{"type":"touchStart","touchPoints":[{"x":x,"y":y,"id":1}]})
        page.clock.run_for(800)
        cdp.send("Input.dispatchTouchEvent",{"type":"touchEnd","touchPoints":[]})
        page.clock.run_for(250)
        assert "닫을 창 없음" in page.locator("#deckMsg").inner_text()
        # Legacy button with no explicit hold automatically receives its paired close.
        page.evaluate("window.__closeError=false;delete window.__server.layout.pages[0].hybrid[0].hold_id;window.__server.revision++")
        page.clock.run_for(4500)
        assert key.get_attribute("data-hold")=="close_custom_0123456789abcdef"
        box=key.bounding_box();x=box["x"]+box["width"]/2;y=box["y"]+box["height"]/2
        cdp.send("Input.dispatchTouchEvent",{"type":"touchStart","touchPoints":[{"x":x,"y":y,"id":1}]})
        page.clock.run_for(800)
        cdp.send("Input.dispatchTouchEvent",{"type":"touchEnd","touchPoints":[]})
        page.clock.run_for(250)
        assert page.evaluate("window.__sent.at(-1)")==["close_custom_0123456789abcdef"]
        page.evaluate("window.__server.layout.pages[0].hybrid[0].hold_disabled=true;window.__server.revision++")
        page.clock.run_for(4500)
        assert key.get_attribute("data-hold") is None
        assert key.locator(".deck-hold-indicator").count()==0
        print("PASS PC-controlled auto profile and long press dispatch, automatic close and explicit disabled override")
        b.close()
if __name__=="__main__":main()
