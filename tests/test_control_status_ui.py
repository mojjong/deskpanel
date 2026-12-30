"""Actual shipped Hybrid DOM: distinguish transport/auth failures from permission."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright
from test_connection_resilience import MOCK
from test_layout_sync import BRIDGE
from test_pointer_connection import SLOW_BRIDGE

ROOT = Path(__file__).resolve().parents[1]

STATUS = r"""
window.__statusOverride=null;
const originalControl=window.DeskPanelNative.control;
window.DeskPanelNative.control=(id,raw)=>{
 if(raw||!__statusOverride)return originalControl(id,raw);
 const {code,data,drop}=__statusOverride;
 if(drop)return; // Native callback timeout
 setTimeout(()=>deskpanelControlResponse(id,code,JSON.stringify(data)),5);
};
"""

CASES = [
    (503, {"error":"route_unavailable"}, "PC 제어 경로 확인 중"),
    (503, {"error":"control_failed"}, "PC 제어 연결 재시도 중"),
    (429, {"error":"busy"}, "PC 제어 처리 중 · 잠시 대기"),
    (401, {"error":"connection_changed"}, "PC 제어 경로 확인 중"),
    (401, {"error":"not_paired"}, "PC 미등록 · 설정에서 PC 등록"),
    (401, {"error":"unauthorized"}, "PC 인증 확인 필요 · 설정에서 PC 연결 확인"),
    (200, {"allowed":False,"available":True,"actions":[]}, "PC에서 제어 권한 승인 필요"),
    (200, {"allowed":False,"available":False,"actions":[]}, "PC 일반 권한 실행 필요"),
    (200, {"allowed":"true","actions":[]}, "PC 제어 응답 확인 중"),
    (403, {"error":"confirmation_invalid"}, "PC 제어 응답 확인 중"),
    (503, {"drop":True}, "PC 제어 연결 재시도 중"),
]

def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("CHROMIUM_EXECUTABLE"), args=["--no-sandbox"])
        page = browser.new_page(viewport={"width":844,"height":390}, has_touch=True, is_mobile=True)
        errors = []
        page.on("pageerror", lambda e:errors.append(str(e)))
        page.add_init_script(MOCK)
        page.add_init_script(BRIDGE + SLOW_BRIDGE + STATUS)
        page.clock.install()
        page.goto((ROOT/"index.html").as_uri())
        page.add_script_tag(path=str(ROOT/"android/app/src/main/assets/native.js"))
        page.evaluate("""__server.layout.hybrid_panel={order:['clock','monitor','touchpad'],hidden:['clock','monitor'],width:50,side:'left',sensitivity:1};__server.revision++;deskpanel.setSource('live');deskpanel.setView('hybrid')""")
        page.clock.run_for(12500)
        pad = page.locator("#padSurface")
        key = page.locator("#deckGrid .deck-key").first
        footer = page.locator("#deckMsg")
        enabled = lambda: pad.get_attribute("aria-disabled") == "false"
        count = lambda: page.evaluate("[__packets.length,__normal]")
        assert enabled() and key.is_enabled()
        # One real UI tap is accepted by the simulated PC while status is valid.
        pad.tap()
        page.clock.run_for(180)
        assert count() == [1,0],count()
        for code, data, expected in CASES:
            page.evaluate("override=>{window.__statusOverride=override;}", {"code":code,"data":data,"drop":data.get("drop",False)})
            page.clock.run_for(12500 if data.get("drop") else 4500)
            assert page.locator("#modeLive").text_content() == "LIVE"
            assert footer.text_content() == expected,(code,data,footer.text_content())
            assert page.locator("#padHint").text_content() == expected
            assert expected in page.locator("#deckSyncInfo").text_content()
            assert not enabled() and key.is_disabled()
            before = count()
            pad.tap()
            key.evaluate("b=>b.click()")
            page.clock.run_for(150)
            assert count() == before
            # Stable error labels should not be rewritten each second, avoiding
            # repeated announcements from the existing aria-live footer.
            if not data.get("drop"):
                page.evaluate("""window.__statusChanges=0;window.__statusObs=new MutationObserver(ms=>__statusChanges+=ms.length);__statusObs.observe(deckMsg,{childList:true,characterData:true,subtree:true})""")
                page.clock.run_for(4500)
                assert page.evaluate("__statusChanges") == 0
                page.evaluate("__statusObs.disconnect()")
            page.evaluate("__statusOverride=null")
            page.clock.run_for(14500 if data.get("drop") else 8500)
            assert enabled() and key.is_enabled(),(code,data,footer.text_content(),page.locator("#padHint").text_content())
            assert expected not in footer.text_content() and "제어 허용" in page.locator("#deckSyncInfo").text_content()
            assert count() == before, "Rejected input was replayed on recovery"
            print(f"PASS {code} {data} -> {expected}; recovered")
        pad.tap()
        page.clock.run_for(180)
        key.tap()
        page.clock.run_for(180)
        assert count() == [2,1],count()
        assert not errors,errors
        browser.close()
    print("PASS live metrics, distinct labels, no repeated announcement, fail-closed controls, no replay and recovery")

if __name__=="__main__":
    main()
