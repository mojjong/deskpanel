"""Verify confirmation in the real WebView-shaped HTML, never execute power commands."""
from pathlib import Path
from playwright.sync_api import sync_playwright
from test_connection_resilience import MOCK
from test_layout_sync import BRIDGE
ROOT=Path(__file__).resolve().parents[1]
POWER=r"""
(() => {
 const powers=[['power_shutdown','PC 종료','⏻'],['power_restart','PC 재시작','↻'],['power_sleep','PC 절전','☾'],['power_lock','PC 잠금','▣']];
 const slots=powers.map(([id,label,icon])=>({label,icon,ids:[id],image:'',color:''}));
 window.__server.layout.pages[0].buttons=slots;
 window.__server.layout.pages[0].hybrid=slots;
 window.__powerCalls=[];window.__approved=true;
 window.DeskPanelNative.control=(id,payload)=>{
   let code=200, data={device:'dev-12345678',allowed:window.__approved,actions:powers.map(([id,label,icon])=>({id,label,icon,pro:false}))};
   if(payload){
     const x=JSON.parse(payload);window.__powerCalls.push(x);
     if(x.actions[0]==='power_shutdown'||x.actions[0]==='power_restart'){
       if(!x.confirmation){code=428;data={error:'confirmation_required',confirmation:'a'.repeat(48)};}
       else data={ok:true};
     }else data={ok:true};
   }
   setTimeout(()=>window.deskpanelControlResponse(id,code,JSON.stringify(data)),5);
 };
})();
"""
def main():
    with sync_playwright() as p:
        b=p.chromium.launch(headless=True,args=["--no-sandbox"])
        page=b.new_page(viewport={"width":844,"height":390})
        page.add_init_script(MOCK);page.add_init_script(BRIDGE+POWER)
        page.clock.install();page.goto((ROOT/"index.html").as_uri())
        page.evaluate("window.deskpanel.setSource('live');window.deskpanel.setView('hybrid')")
        page.clock.run_for(5000)
        def calls(): return page.evaluate("window.__powerCalls")
        key=page.locator(".deck-key")
        popup=page.locator("#deckPowerConfirm")
        assert key.nth(0).locator('svg[data-deck-glyph="power"]').count()==1
        assert key.nth(1).locator('svg[data-deck-glyph="restart"]').count()==1
        # Both confirmation dialogs: equal size; affirmative action on the left.
        for width,height in [(844,390),(640,310),(1280,800)]:
            page.set_viewport_size({"width":width,"height":height})
            for pos,label in [(0,"종료"),(1,"재시작")]:
                key.nth(pos).click()
                yes=popup.get_by_role("button",name=label,exact=True)
                no=popup.get_by_role("button",name="취소",exact=True)
                a,bx=yes.bounding_box(),no.bounding_box()
                assert a and bx and abs(a["width"]-bx["width"])<=1 and abs(a["height"]-bx["height"])<=1
                assert a["height"]>=48 and a["x"]+a["width"]<=bx["x"] and abs(a["y"]-bx["y"])<=1
                assert no.evaluate("(e)=>document.activeElement===e"),"cancel remains the safe default"
                no.click()
                assert not calls()
        page.set_viewport_size({"width":844,"height":390})
        key.nth(0).click();assert popup.is_visible() and not calls()
        popup.get_by_role("button",name="취소").click();assert not popup.count() and not calls()
        key.nth(0).click();page.keyboard.press("Escape");assert not popup.count() and not calls()
        key.nth(1).click();assert popup.get_by_role("heading").inner_text()=="PC 재시작할까요?"
        page.evaluate("window.deskpanel.cancelPowerConfirmation()");assert not popup.count() and not calls()
        key.nth(0).click();popup.get_by_role("button",name="종료",exact=True).click()
        page.clock.run_for(500)
        xs=calls();assert len(xs)==2 and xs[0]["id"]==xs[1]["id"] and xs[1]["confirmation"]=="a"*48
        key.nth(1).click();popup.get_by_role("button",name="재시작",exact=True).click()
        page.clock.run_for(500);assert len(calls())==4
        key.nth(2).click();page.clock.run_for(200)
        key.nth(3).click();page.clock.run_for(200)
        assert len(calls())==6 and calls()[-2]["actions"]==["power_sleep"] and calls()[-1]["actions"]==["power_lock"]
        key.nth(0).click();page.clock.run_for(31000);assert not popup.count() and len(calls())==6
        page.evaluate("window.deskpanel.setView('control')");page.clock.run_for(300)
        key.nth(1).click();assert popup.is_visible()
        page.evaluate("window.deskpanel.setView('hybrid')");assert not popup.count() and len(calls())==6
        print("PASS power confirmation/cancel/back/timeout, one-time challenge, sleep and lock, mode switch")
        b.close()
if __name__=="__main__":main()
