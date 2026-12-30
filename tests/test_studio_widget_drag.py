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
            assert page.locator("nav .legacy").count()==0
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
            def set_range(selector,target,step):
                control=page.locator(selector)
                control.focus()
                count=round((target-float(control.input_value()))/step)
                for _ in range(abs(count)):
                    control.press("ArrowRight" if count>0 else "ArrowLeft")
                assert float(control.input_value())==target
            def set_number(selector,value):
                control=page.locator(selector)
                control.focus()
                control.press("Control+A")
                page.keyboard.type(str(value))
                assert float(control.input_value())==float(value)
            def widgets(checked, hidden=None):
                page.click("#widgets")
                assert page.locator("#widget-order button").count() == 0
                assert page.locator("#widget-order input[type=checkbox]").count() == 3
                for text in checked:
                    page.get_by_label(text,exact=True).check()
                for text in hidden or []:
                    page.get_by_label(text,exact=True).uncheck()
                page.locator('input[name="widget-side"][value="right"]').check()
                set_range("#widget-width-range",57,1)
                expect(page.locator("#widget-width")).to_have_value("57")
                if page.locator("#widget-sensitivity-section").is_visible():
                    set_range("#widget-sensitivity-range",2.2,.1)
                    expect(page.locator("#widget-sensitivity")).to_have_value("2.2")
                page.click("#widget-apply")
            assert clean()
            original_pages=pages()
            page.click('[data-slot="2"]')
            # The settings modal is a draft transaction with a live read-only
            # layout preview, not a second editor or actual touchpad input.
            page.click("#widgets")
            expect(page.locator("#widget-visible-count")).to_have_text("2 / 3 표시")
            assert not page.locator("#widget-sensitivity-section").is_visible()
            page.click("#widget-apply")
            assert clean() and panel()["width"]==38
            page.click("#widgets")
            page.locator(".widget-choice").filter(has_text="터치패드").click()
            expect(page.locator("#widget-visible-count")).to_have_text("3 / 3 표시")
            expect(page.locator("#widget-sensitivity-section")).to_be_visible()
            page.locator('input[name="widget-side"][value="left"]').focus()
            page.keyboard.press("ArrowRight")
            expect(page.locator('input[name="widget-side"][value="right"]')).to_be_checked()
            expect(page.locator("#widget-mini-preview")).to_have_attribute("data-side","right")
            set_range("#widget-width-range",52,1)
            expect(page.locator("#widget-width")).to_have_value("52")
            expect(page.locator("#widget-mini-ratio")).to_have_text("위젯 52% · 버튼 48%")
            set_number("#widget-width",47)
            expect(page.locator("#widget-width-range")).to_have_value("47")
            set_range("#widget-sensitivity-range",1.5,.1)
            expect(page.locator("#widget-sensitivity")).to_have_value("1.5")
            set_number("#widget-sensitivity",2.25)
            assert clean() and panel()["width"]==38 and order()==["clock","monitor"]
            page.keyboard.press("Escape")
            expect(page.locator("#widget-dialog")).not_to_be_visible()
            assert clean() and panel()["width"]==38 and order()==["clock","monitor"]
            # On a small viewport the footer and controls remain reachable and
            # the modal never creates horizontal overflow, including forced colors.
            page.set_viewport_size({"width":500,"height":400})
            page.emulate_media(forced_colors="active")
            page.click("#widgets")
            dimensions=page.locator("#widget-dialog").evaluate("(n)=>[n.scrollWidth,n.clientWidth,n.getBoundingClientRect().height]")
            assert dimensions[0]<=dimensions[1]+1 and dimensions[2]<=400
            page.click("#widget-cancel")
            page.emulate_media(forced_colors="none")
            page.set_viewport_size({"width":1458,"height":800})
            assert clean()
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
            assert panel()["sensitivity"]==2.2
            page.click("#widgets")
            assert not page.locator("#widget-sensitivity-section").is_visible()
            page.click("#widget-apply")
            assert clean() and panel()["sensitivity"]==2.2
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
