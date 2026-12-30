"""Regression: LIVE and approved deck controls while a touchpad handshake is slow."""
import os
import re
from pathlib import Path
from playwright.sync_api import sync_playwright
from test_connection_resilience import MOCK
from test_layout_sync import BRIDGE

ROOT=Path(__file__).resolve().parents[1]
# Use the same NativeBridge control callback and exact wire values as the app.
# Simulate a slow but successful open (under the native 1500ms call timeout)
# and independently check each packet against the PC's monotonic deadline.
SLOW_BRIDGE=r"""
window.__openLag=650;window.__openCode=200;window.__generation=0;
window.__pointerLog=[];window.__packets=[];window.__normal=0;window.__approved=true;
window.__serverOffset=150000;window.__lastOpenRtt=null;window.__clockLag=5;window.__forceStale=false;window.__motionError='';
window.DeskPanelNative.control=(id,raw)=>{
 const p=raw?JSON.parse(raw):null;
 const reply=(code,d,delay=5)=>setTimeout(()=>deskpanelControlResponse(id,code,JSON.stringify(d)),delay);
 if(!p)return reply(200,{allowed:__approved,device:__server.device,pointer_v:1,pointer_gestures_v:1,pointer_clock_v:1,actions:[]});
 if(!p.pointer){__normal++;return reply(200,{ok:true});}
 __pointerLog.push(p);
 if(!__approved)return reply(403,{error:'control_not_approved'});
 if(p.pointer==='open'){
   const code=__openCode, lag=__openLag;
   if(code!==200)return reply(code,{error:code===429?'busy':'control_not_approved'},lag);
   const session=String(++__generation).padStart(32,'0');
   // The timestamp is sampled by the PC after an outbound hop, not when
   // Android started the request, while the slower return path is variable.
   const server_ms=Math.floor(__serverOffset+performance.now()+Math.min(lag/2,250));
   const sent=performance.now();
   return setTimeout(()=>{
     __lastOpenRtt=Math.round(performance.now()-sent);
     deskpanelControlResponse(id,200,JSON.stringify({ok:true,session,server_ms}));
   },lag);
 }
 if(p.pointer==='clock'){
   if(p.session!==String(__generation).padStart(32,'0'))return reply(409,{error:'pointer_session_changed'});
   return reply(200,{ok:true,server_ms:Math.floor(__serverOffset+performance.now()+Math.min(__clockLag/2,250))},__clockLag);
 }
 if(__motionError)return reply(503,{error:__motionError},20);
 if(__forceStale){__forceStale=false;return reply(409,{error:'stale_pointer',clock:true},20);}
 const now=Math.floor(__serverOffset+performance.now()+20);
 const fresh=p.session===String(__generation).padStart(32,'0')&&p.deadline_ms>=now&&p.deadline_ms<=now+900;
 if(fresh)__packets.push(p);
 return reply(fresh?200:409,fresh?{ok:true}:{error:'stale_pointer',clock:true},20);
};
"""

def main():
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM_EXECUTABLE'),args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':844,'height':390},has_touch=True,is_mobile=True)
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.add_init_script(MOCK);page.add_init_script(BRIDGE+SLOW_BRIDGE)
        page.clock.install();page.goto((ROOT/'index.html').as_uri())
        page.add_script_tag(path=str(ROOT/'android/app/src/main/assets/native.js'))
        page.evaluate("""__server.layout.hybrid_panel={order:['clock','monitor','touchpad'],hidden:['clock','monitor'],width:50,side:'left',sensitivity:1};__server.revision++;deskpanel.setSource('live');deskpanel.setView('hybrid')""")
        page.clock.run_for(12500)
        pad=page.locator('#padSurface')
        enabled=lambda:pad.get_attribute('aria-disabled')=='false'
        count=lambda:page.evaluate('__packets.length')
        assert page.locator('#modeLive').text_content()=='LIVE'
        key=page.locator('#deckGrid .deck-key').first
        assert key.is_enabled()
        key.tap();page.clock.run_for(180);assert page.evaluate('__normal')==1
        # beta.56 discarded every valid 650ms open and stayed waiting forever.
        assert enabled(),page.locator('#padHint').text_content()
        # Fake-timer versions can round/schedule callback execution differently.
        # Check the reported delay against the measured slow response, not an
        # exact string literal: it must still exceed the old 400ms rejection.
        observed=page.locator('#padDiagnostics').text_content()
        rtt=re.search(r'연결 응답 (\d+)ms',observed)
        measured=page.evaluate('__lastOpenRtt')
        assert rtt and 500<=measured<=1000 and abs(int(rtt.group(1))-measured)<=25,(observed,measured)
        print(f'PASS measured slow open: {measured}ms; UI reported {rtt.group(1)}ms')
        # Opening Settings pauses pointer input but retains the displayed last
        # handshake state instead of masking the original result as inactive.
        diagnostic=page.locator('#padDiagnostics').text_content()
        page.locator('#cornerBtn').tap();page.clock.run_for(1250)
        assert not enabled() and page.locator('#padDiagnostics').text_content()==diagnostic
        page.evaluate('deskpanel.closeDrawer()');page.clock.run_for(2500);assert enabled()
        pad.tap();page.clock.run_for(180)
        assert count()==1 and page.evaluate("__packets[0].button")=='left'
        # The same route/session can lose its native pointer lease independent
        # of metrics or deck approval. Reset immediately and reopen, never replay.
        page.evaluate("deskpanelPointerInvalidated()")
        assert not enabled()
        pad.tap();page.clock.run_for(100);assert count()==1
        page.clock.run_for(2500);assert enabled()
        pad.tap();page.clock.run_for(180);assert count()==2
        # Failed busy open yields a specific message then recovers when released.
        page.evaluate("__openCode=429;deskpanelPointerInvalidated()");page.clock.run_for(2500)
        assert not enabled() and '처리 중' in page.locator('#padHint').text_content()
        page.evaluate("__openCode=200");page.clock.run_for(3500);assert enabled()
        # An in-flight open may finish after disconnect: never use it or resend taps.
        page.evaluate("__openLag=1200;deskpanelPointerInvalidated()")
        # Begin the delayed open, then switch to simulation before it completes.
        page.clock.run_for(1050)
        assert not enabled()
        page.evaluate("deskpanel.setSource('sim')")
        page.clock.run_for(2500);pad.tap();page.clock.run_for(200)
        assert count()==2 and not enabled()
        page.evaluate("deskpanel.setSource('live')")
        page.clock.run_for(6500);assert enabled()
        pad.tap();page.clock.run_for(180);assert count()==3
        # A 1.434s delayed successful open requires a fresh effect-free clock
        # sample before we enable the pad. Both are valid on the same approved lease.
        before=count()
        page.evaluate("__openLag=1434;__clockLag=550;deskpanelPointerInvalidated()")
        page.clock.run_for(2000);assert not enabled()
        pad.tap();page.clock.run_for(100);assert count()==before
        page.clock.run_for(1700);assert enabled(),page.locator('#padDiagnostics').text_content()
        assert '시간 보정' in page.locator('#padDiagnostics').text_content()
        pad.tap();page.clock.run_for(180);assert count()==before+1
        # Safe stale rejection recalibrates without opening or replaying the
        # rejected input. The user must perform a new tap after calibration.
        before=count()
        page.evaluate("__forceStale=true;__clockLag=500")
        pad.tap();page.clock.run_for(100)
        assert not enabled() and count()==before
        sent=page.evaluate("__pointerLog.filter(p=>p.pointer==='click').length")
        pad.tap();page.clock.run_for(100);assert count()==before
        page.clock.run_for(800);assert enabled()
        assert page.evaluate("__pointerLog.filter(p=>p.pointer==='click').length")==sent
        pad.tap();page.clock.run_for(180);assert count()==before+1
        # A true network input timeout is distinct from a session or OS error.
        page.evaluate("__motionError='pc_timeout'")
        pad.tap();page.clock.run_for(200)
        assert not enabled() and '입력 HTTP 503 / pc_timeout' in page.locator('#padDiagnostics').text_content()
        page.evaluate("__motionError='';__clockLag=1000")
        page.clock.run_for(4500);assert not enabled()
        before=count();pad.tap();page.clock.run_for(100);assert count()==before
        page.evaluate("__clockLag=5");page.clock.run_for(4500);assert enabled()
        # Preserve approval. New PC may still have a cached panel, but a different
        # identity or unapproved device must not receive pointer packets.
        page.evaluate("__approved=false")
        page.clock.run_for(4500);assert not enabled()
        pad.tap();page.clock.run_for(200);assert count()==before
        assert '승인 필요' in page.locator('#padHint').text_content()
        assert not errors,errors
        browser.close()
    print('PASS LIVE+normal control, 650ms successful open, bounded deadline, native invalidation, busy retry, 1200/1434ms open recovery with clock calibration, timeout phase diagnosis, offline/no replay, approval')
if __name__=='__main__':main()
