"""Exercise the shipped Hybrid DOM and actual Chromium touch events using a stub paired PC."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright
from test_connection_resilience import MOCK
from test_layout_sync import BRIDGE

ROOT = Path(__file__).resolve().parents[1]
PAD = r"""
window.__callsPad=[];window.__allowed=true;window.__lag=5;
window.__server.layout.pages[0].hybrid[0].label='다음 곡';
window.DeskPanelNative.control=(id,payload)=>{
 const p=payload?JSON.parse(payload):null;
 if(p)window.__callsPad.push(p);
 const d=!p?{allowed:window.__allowed,pointer_v:1,device:window.__server.device,actions:[]}:
   p.pointer==='open'?{ok:true,session:'a'.repeat(32),server_ms:1234000}:{ok:true};
 setTimeout(()=>window.deskpanelControlResponse(id,200,JSON.stringify(d)),p&&p.pointer!=='open'?window.__lag:5);
};
"""

def main():
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM_EXECUTABLE'),args=['--no-sandbox'])
        for width,height in [(740,310),(844,390),(1280,800)]:
            page=browser.new_page(viewport={'width':width,'height':height},has_touch=True,is_mobile=True)
            errors=[]
            page.on('pageerror',lambda e: errors.append(str(e)))
            page.add_init_script(MOCK);page.add_init_script(BRIDGE+PAD)
            page.clock.install();page.goto((ROOT/'index.html').as_uri())
            page.add_script_tag(path=str(ROOT/'android/app/src/main/assets/native.js'))
            page.evaluate("deskpanel.setSource('live');deskpanel.setView('hybrid')")
            page.clock.run_for(5500)
            assert not page.locator('#hybridTouchpad').is_visible()
            assert [x['pointer'] for x in page.evaluate("window.__callsPad")]==[]
            assert page.locator('.deck-key').count()==9
            page.evaluate("""__server.layout.hybrid_panel={order:['touchpad','clock','monitor'],hidden:[],width:44,side:'right',sensitivity:1.5};__server.revision++;deskpanelNativeWeather('서울',-2,'맑음',false)""")
            page.clock.run_for(5500)
            assert page.locator('#padRight').is_enabled(),page.locator('#padHint').text_content()
            box=lambda sel:page.locator(sel).bounding_box()
            pad,clock,metrics,keys,surface=map(box,['#hybridTouchpad','.clock-wrap','#pcStatus','#deckGrid','#padSurface'])
            assert keys['x']+keys['width']<pad['x'] and pad['y']+pad['height']<=clock['y']+1
            assert clock['y']+clock['height']<=metrics['y']+1 and metrics['y']+metrics['height']<=height
            assert surface['height']>=32 and .40<pad['width']/width<.47,(width,pad,surface)
            assert box('#pcCardRam')['y']+box('#pcCardRam')['height']<=metrics['y']+metrics['height']+2
            folder=os.environ.get('DESKPANEL_PREVIEW')
            if folder:page.screenshot(path=str(Path(folder)/('hybrid-touchpad-%sx%s.png'%(width,height))))
            cdp=page.context.new_cdp_session(page)
            x,y=surface['x']+surface['width']*.35,surface['y']+surface['height']*.6
            def touch(kind,coords):
                cdp.send('Input.dispatchTouchEvent',{'type':kind,'touchPoints':[{'x':a,'y':b,'id':i} for i,a,b in coords]})
            def data():return [q for q in page.evaluate('__callsPad') if q.get('pointer') not in ('open','close')]
            touch('touchStart',[(1,x,y)]);touch('touchEnd',[]);page.clock.run_for(150)
            assert [a['button'] for a in data()]==['left']
            page.locator('#padRight').tap();page.clock.run_for(150)
            assert [a['button'] for a in data()]==['left','right']
            touch('touchStart',[(1,x,y)]);touch('touchMove',[(1,x+8,y+6)]);touch('touchEnd',[]);page.clock.run_for(180)
            assert data()[-1]['pointer']=='move' and (data()[-1]['dx'],data()[-1]['dy'])==(12,9),data()
            touch('touchStart',[(1,x,y),(2,x+25,y)])
            touch('touchMove',[(1,x,y-33),(2,x+25,y-33)])
            touch('touchEnd',[]);page.clock.run_for(170)
            assert data()[-1]['pointer']=='scroll' and data()[-1]['steps']==1,data()
            orders=[q['seq'] for q in data()];assert len(set(orders))==len(orders) and orders==sorted(orders)
            # Cancellation and route changes discard partial gestures and unsent work.
            before=len(data());touch('touchStart',[(1,x,y)]);touch('touchCancel',[]);page.clock.run_for(1600)
            assert len(data())==before
            assert page.locator('#padLeft').is_enabled()
            page.evaluate("__lag=600");touch('touchStart',[(1,x,y)]);touch('touchMove',[(1,x+12,y)])
            touch('touchMove',[(1,x+23,y)]);page.evaluate("deskpanel.setSource('sim')")
            touch('touchEnd',[]);sent=len(data());page.clock.run_for(1800);assert len(data())==sent
            assert page.locator('#padRight').is_disabled()
            page.evaluate("deskpanel.setSource('live')");page.clock.run_for(5200);assert len(data())==sent
            page.evaluate("window.__allowed=false");page.clock.run_for(5000)
            assert page.locator('#padRight').is_disabled() and len(data())==sent
            # Restore a conventional left-hand layout and take a second, real app capture.
            page.evaluate("__allowed=true;__server.layout.hybrid_panel.side='left';__server.layout.hybrid_panel.width=38;__server.layout.hybrid_panel.order=['clock','monitor','touchpad'];__server.revision++")
            page.clock.run_for(10500)
            assert page.locator('#padLeft').is_enabled() and box('#hybridTouchpad')['x']<box('#deckGrid')['x'],page.evaluate("({hint:padHint.textContent,side:live.dataset.panelSide,events:__callsPad,msg:deckMsg.textContent})")
            if folder:page.screenshot(path=str(Path(folder)/('hybrid-touchpad-left-%sx%s.png'%(width,height))))
            # New device with legacy layout must not inherit the old PC's touchpad/layout.
            page.evaluate("__server.device='dev-abcdef01';delete __server.layout.hybrid_panel;__server.revision++")
            page.clock.run_for(4600);assert not page.locator('#hybridTouchpad').is_visible()
            assert page.locator('.deck-key').count()==9
            assert not errors,errors
            page.close()
        browser.close()
    print('PASS legacy defaults, 3 phone/tablet layouts, reorder/swap, 9 keys, tap, explicit buttons, scaled movement, scroll, cancellation, approval, PC switch and no offline replay')
if __name__=='__main__':main()
