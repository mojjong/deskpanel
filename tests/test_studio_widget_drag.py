"""Actual Chromium pointer/keyboard paths for Studio hybrid preview, no PC input."""
import os
import shutil
import tempfile
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as p:
        # Copy only the shipped frontend, no user files or live native bridge.
        assets = Path(temp) / "assets"
        shutil.copytree(ROOT / "studio_webview/assets", assets)
        # The packaged build generates these. Stub only artwork for this input test.
        (assets / "icons.js").write_text("window.STUDIO_ICONS={};window.STUDIO_BUILTINS={};", encoding="utf-8")
        browser = p.chromium.launch(executable_path=os.getenv("CHROMIUM_EXECUTABLE"), args=["--no-sandbox"])
        try:
            page = browser.new_page(viewport={"width":1458,"height":800}, has_touch=True)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto((assets / "index.html").as_uri() + "?standalone")
            page.click("#nav-editor")
            expect(page.locator("#widgets")).to_be_enabled()
            widget = lambda name: page.locator(f'[data-widget="{name}"]')
            order = lambda: page.locator("#widgets-preview [data-widget]").evaluate_all("(nodes)=>nodes.map(n=>n.dataset.widget)")
            panel = lambda: page.evaluate("JSON.parse(JSON.stringify(currentPanel()))")
            clean = lambda: page.evaluate("!state().dirty")
            pages = lambda: page.evaluate("JSON.stringify(state().layout.pages)")
            def save():
                page.click("#save")
                expect(page.locator("#status")).to_have_text("저장 완료 · 기기 동기화 대기")
                assert clean() and not page.evaluate("state().saving")
            def point(name):
                rect = widget(name).bounding_box()
                return rect["x"] + rect["width"]/2, rect["y"] + rect["height"]/2
            def drag(source, target=None, cancel=False):
                x,y = point(source)
                page.mouse.move(x,y)
                page.mouse.down()
                if target:
                    page.mouse.move(*point(target), steps=8)
                else:
                    page.mouse.move(x+2,y+2)
                if cancel:
                    page.keyboard.press("Escape")
                page.mouse.up()
            def widgets(checked, hidden=None):
                page.click("#widgets")
                assert page.locator("#widget-order button").count() == 0
                assert page.locator("#widget-order input[type=checkbox]").count() == 3
                for text in checked:
                    page.get_by_label(text,exact=True).check()
                for text in hidden or []:
                    page.get_by_label(text,exact=True).uncheck()
                page.select_option("#widget-side", "right")
                for selector,target,step in [("#widget-width",57,1),("#widget-sensitivity",2.2,.1)]:
                    control=page.locator(selector)
                    control.focus()
                    count=round((target-float(control.input_value()))/step)
                    for _ in range(abs(count)):
                        control.press("ArrowUp" if count>0 else "ArrowDown")
                    assert float(control.input_value())==target
                page.click("#widget-apply")
            assert clean()
            original_pages=pages()
            page.click('[data-slot="2"]')
            widgets(["터치패드"])
            save()
            assert order()==["clock","monitor","touchpad"]
            drag("clock") # click/small jitter is not a move
            assert clean()
            drag("clock","touchpad",cancel=True)
            assert clean() and order()==["clock","monitor","touchpad"]
            # Native WebView2 may silently lose capture. Exercise actual input
            # with capture unavailable: releasing over the key grid must clear
            # the gesture without editing keys, and the next drag must work.
            widget("clock").evaluate("(n)=>{n.setPointerCapture=()=>{}}")
            x,y=point("clock")
            key=page.locator('[data-slot="5"]').bounding_box()
            page.mouse.move(x,y);page.mouse.down()
            page.mouse.move(key["x"]+key["width"]/2,key["y"]+key["height"]/2,steps=8)
            page.mouse.up()
            assert page.evaluate("widgetDrag===null && slot===2")
            assert clean() and order()==["clock","monitor","touchpad"] and pages()==original_pages
            widget("clock").evaluate("(n)=>{delete n.setPointerCapture}")
            drag("clock","touchpad")
            assert order()==["monitor","touchpad","clock"]
            assert page.evaluate("state().dirty && slot===2") and pages()==original_pages
            assert panel()=={"order":["monitor","touchpad","clock"],"hidden":[],"width":57,"side":"right","sensitivity":2.2}
            assert widget("clock").evaluate("(n)=>document.activeElement===n")
            widget("clock").press("ArrowUp")
            assert order()==["monitor","clock","touchpad"]
            # Touch: actual pointer capture from a one-finger drag, not a live tap.
            cdp=page.context.new_cdp_session(page)
            x,y=point("touchpad")
            tx,ty=point("monitor")
            def touch(typ,points):
                cdp.send("Input.dispatchTouchEvent",{"type":typ,"touchPoints":points})
            touch("touchStart",[{"x":x,"y":y,"id":1}])
            touch("touchMove",[{"x":tx,"y":ty,"id":1}])
            touch("touchEnd",[])
            assert order()==["touchpad","monitor","clock"]
            save()
            # Hidden widget remains at its canonical index, even after a visible move.
            widgets([],["시스템 모니터"])
            save()
            assert order()==["touchpad","clock"]
            drag("clock","touchpad")
            assert order()==["clock","touchpad"]
            assert panel()["order"]==["clock","monitor","touchpad"]
            assert panel()["hidden"]==["monitor"]
            page.click("#nav-dashboard");page.click("#nav-editor")
            assert order()==["clock","touchpad"] and pages()==original_pages
            page.click("#mode-pet")
            assert page.locator("#widgets-preview [data-widget]").count()==0
            page.click("#mode-control")
            assert not page.locator("#widgets-preview").is_visible()
            page.click("#mode-hybrid");assert order()==["clock","touchpad"]
            save()
            # Only one visible widget is not draggable, and the last checkbox is guarded.
            widgets([],["터치패드"])
            save()
            assert order()==["clock"] and widget("clock").is_disabled()
            page.click("#widgets")
            page.get_by_label("시계",exact=True).click()
            assert page.get_by_label("시계",exact=True).is_checked()
            expect(page.locator("#widget-error")).to_have_text("한 개 이상 표시해야 합니다.")
            page.locator('#widget-dialog button[value="cancel"]').click()
            assert clean() and pages()==original_pages
            assert not errors,errors
            print("PASS Studio widget mouse/touch/keyboard reorder, canceled/tap paths, hidden positions, mode retention, draft/save and last-widget guard")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
