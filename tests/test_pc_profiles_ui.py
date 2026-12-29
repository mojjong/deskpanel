"""Regression: one WebView storage origin, separate PC layouts across reloads."""
from pathlib import Path
from playwright.sync_api import sync_playwright
from test_connection_resilience import MOCK
from test_layout_sync import BRIDGE

ROOT = Path(__file__).resolve().parents[1]
PC2 = "d46f03f4-a50e-4fc2-8b4a-061e0320f975"
KEY = "deskpanel.control.layout.v1"

def main():
    with sync_playwright() as p:
        import os
        opts = {"executable_path": os.environ["CHROMIUM_PATH"]} if os.environ.get("CHROMIUM_PATH") else {}
        browser = p.chromium.launch(headless=True, args=["--no-sandbox"], **opts)
        page = browser.new_page(viewport={"width":844,"height":390})
        page.add_init_script(MOCK)
        page.add_init_script(BRIDGE + r"""
            (() => {
                const is2 = localStorage.getItem('test-active') === 'pc2';
                DeskPanelNative.profileCacheId = () => is2 ? '""" + PC2 + r"""' : 'legacy';
                if (is2) {
                    __server.device = 'dev-abcdef01';
                    __server.layout.pages[0].buttons[0].label = 'PC2 only';
                    __server.layout.pages[0].hybrid[0].label = 'PC2 hybrid';
                }
                if (localStorage.getItem('test-offline') === 'true') __layoutOffline = true;
            })();
        """)
        page.clock.install()
        page.goto((ROOT/"index.html").as_uri())
        def sync():
            page.evaluate("window.deskpanel.setSource('live');window.deskpanel.setView('control')")
            page.clock.run_for(6000)
        sync()
        assert page.locator(".deck-name").first.inner_text() == "Control A"
        original = page.evaluate("(k)=>localStorage.getItem(k)", KEY)
        page.evaluate("localStorage.setItem('test-active','pc2')")
        page.reload()
        sync()
        assert page.locator(".deck-name").first.inner_text() == "PC2 only"
        assert page.evaluate("(k)=>localStorage.getItem(k)", KEY) == original
        assert page.evaluate("(k)=>JSON.parse(localStorage.getItem(k)).sync.device", KEY+"."+PC2) == "dev-abcdef01"
        page.evaluate("localStorage.setItem('test-active','pc1');localStorage.setItem('test-offline','true')")
        page.reload()
        sync()
        assert page.locator(".deck-name").first.inner_text() == "Control A"
        page.evaluate("localStorage.setItem('test-active','pc2')")
        page.reload()
        sync()
        assert page.locator(".deck-name").first.inner_text() == "PC2 only"
        assert page.evaluate("window.__posts") == 0
        print("PASS legacy PC → PC2 → PC1 → PC2; separate offline caches, no cross-PC layout uploads")
        browser.close()

if __name__ == "__main__":
    main()
