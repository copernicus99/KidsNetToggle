import threading

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from conftest import PASSWORD


def test_dashboard_buttons_follow_both_statuses(app):
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1100, "height": 1050})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{server.server_port}")
            page.get_by_label("App password").fill(PASSWORD)
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page.locator("#guest-state")).to_have_text("ON")
            expect(page.locator("#ethernet-state")).to_have_text("ON")
            expect(page.locator("#on")).to_be_disabled()
            expect(page.locator("#on")).to_have_attribute("aria-pressed", "true")
            expect(page.locator("#off")).to_be_enabled()
            page.locator("#off").click()
            expect(page.locator("#guest-state")).to_have_text("OFF")
            expect(page.locator("#ethernet-state")).to_have_text("OFF")
            expect(page.locator("#off")).to_be_disabled()
            expect(page.locator("#off")).to_have_attribute("aria-pressed", "true")
            expect(page.locator("#on")).to_be_enabled()
            page.locator("#on").click()
            expect(page.locator("#guest-state")).to_have_text("ON")
            expect(page.locator("#ethernet-state")).to_have_text("ON")
            expect(page.locator("#on")).to_have_attribute("aria-pressed", "true")
            assert "JIMSNET_DAD_ONLY" in page.inner_text("body")
            assert not errors
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=5)
