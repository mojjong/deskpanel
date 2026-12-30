"""Regression checks for every checkbox in the actual WebView settings drawer."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright
from test_connection_resilience import MOCK

ROOT = Path(__file__).resolve().parents[1]


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("CHROMIUM_EXECUTABLE"), args=["--no-sandbox"])
        page = browser.new_page(viewport={"width":844,"height":390}, has_touch=True, is_mobile=True)
        page.add_init_script(MOCK)
        # Make Wake Lock available without touching real device power settings,
        # while allowing deterministically unsupported-mode coverage below.
        page.add_init_script("""Object.defineProperty(navigator, 'wakeLock', {
            configurable:true, value:{request:async()=>({release:async()=>{},addEventListener:()=>{}})}
        })""")
        page.goto((ROOT / "index.html").as_uri())
        page.locator("#cornerBtn").click()
        checks = page.get_by_role("checkbox")
        assert checks.count() == 5
        for check in checks.all():
            assert check.evaluate("e=>e.labels.length") == 1
            assert check.evaluate("e=>getComputedStyle(e).width") == "22px"
            check.scroll_into_view_if_needed()
            check.focus()
            page.keyboard.press("Tab")
            page.keyboard.press("Shift+Tab")
            assert check.evaluate("e=>document.activeElement===e && getComputedStyle(e).outlineWidth==='2px'")
            was = check.is_checked()
            page.keyboard.press("Space")
            assert check.is_checked() != was
            checked = check.is_checked()
            assert check.evaluate("e=>getComputedStyle(e).backgroundImage!=='none'") == checked
            check.locator("xpath=..").locator("span").first.click()
            assert check.is_checked() == was
        # Toggle four persisted settings, reload, and verify without relying
        # on private storage internals. Wake Lock is intentionally session-only.
        before = {key:page.locator("#"+key).is_checked() for key in
                  ("chkNightAuto","chkShift","chkFxBusy","chkFxHot")}
        for key in before:page.locator("#"+key).click()
        page.reload();page.locator("#cornerBtn").click()
        for key,state in before.items():assert page.locator("#"+key).is_checked()!=state
        page.close()
        page = browser.new_page()
        page.add_init_script(MOCK)
        page.add_init_script("Object.defineProperty(navigator,'wakeLock',{configurable:true,value:undefined})")
        page.goto((ROOT / "index.html").as_uri())
        page.locator("#cornerBtn").click()
        wake = page.locator("#chkWake")
        assert wake.is_disabled() and not wake.is_checked()
        assert wake.evaluate("e=>getComputedStyle(e).borderTopColor") == "rgb(100, 138, 129)"
        browser.close()
        print("PASS all five WebView checkboxes: labels, 22px markers, keyboard focus/toggle, real clicks, persistence and unsupported Wake Lock")


if __name__ == "__main__":
    main()
