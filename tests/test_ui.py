import threading

import pytest
from playwright.sync_api import expect
from werkzeug.serving import make_server

from conftest import PASSWORD


@pytest.fixture
def dashboard(app, browser):
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    context = browser.new_context(viewport={"width": 1100, "height": 1050})
    page = context.new_page()
    try:
        page.goto(f"http://127.0.0.1:{server.server_port}")
        page.get_by_label("App password").fill(PASSWORD)
        page.get_by_role("button", name="Sign in", exact=True).click()
        yield page
    finally:
        context.close()
        server.shutdown()
        thread.join(timeout=5)


def test_dashboard_buttons_follow_both_statuses(dashboard):
    page = dashboard
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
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


def test_mixed_and_stale_statuses_are_explicit(dashboard):
    page = dashboard
    expect(page.locator("#guest-state")).to_have_text("ON")
    expect(page.locator("#on")).to_have_attribute("aria-pressed", "true")

    def mixed(route):
        route.fulfill(json={"configuration": {"configured": True, "ap_name": "Garage"},
            "job": None, "components": {
                "guest": {"enabled": False, "phase": "read", "checked_at": None},
                "ethernet": {"enabled": True, "phase": "read", "checked_at": None}}})

    page.route("**/api/status", mixed)
    expect(page.locator("#overall")).to_have_text("Mixed settings")
    expect(page.locator("#on")).to_be_enabled()
    expect(page.locator("#off")).to_be_enabled()
    expect(page.locator("#on")).to_have_attribute("aria-pressed", "false")
    page.unroute("**/api/status", mixed)
    page.route("**/api/status", lambda route: route.abort())
    expect(page.locator("#guest-state")).to_have_text("Stale")
    expect(page.locator("#overall")).to_have_text("Connection lost")
    expect(page.locator("#off")).to_be_disabled()
    expect(page.locator("#on")).to_be_disabled()
    expect(page.locator("#on")).to_have_attribute("aria-pressed", "false")
