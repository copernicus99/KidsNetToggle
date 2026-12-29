import pytest

from kidsnet.config import Settings
from kidsnet.jobs import UserError
from kidsnet.nebula import Nebula
from kidsnet.selectors import MATCH_SELECTED_NAMES, PICKER


HTML = '''<!doctype html><html><body>
<div>PWRC-ORG</div><div>JIMS-SITE</div>
<input id="name" value="JIMSNET_GUEST">
<input id="guest" type="checkbox"><input id="dad" type="checkbox" checked>
<table><tr><th>Access point</th></tr>
<tr onclick="document.querySelector('#dialog').hidden=false"><td>Garage</td><td>LAN1</td></tr>
<tr><td>Other AP</td><td>LAN1</td></tr></table>
<div id="dialog" hidden><div>LAN1</div><input id="lan" type="checkbox">
<button id="ok" onclick="this.parentElement.hidden=true">OK</button></div>
<button id="save" onclick="localStorage.setItem('guest',String(guest.checked));
localStorage.setItem('lan',String(lan.checked));window.saves=(window.saves||0)+1">Save</button>
<script>
guest.checked=localStorage.getItem('guest')!=='false';
lan.checked=localStorage.getItem('lan')!=='false';
</script></body></html>'''


@pytest.fixture
def controller(browser, tmp_path):
    context = browser.new_context()
    context.route("**/*", lambda route: route.fulfill(content_type="text/html", body=HTML))
    adapter = Nebula(Settings(tmp_path))
    adapter.page = context.new_page()
    yield adapter
    context.close()


def topology():
    return {"version": 1, "asus_guest_disabled": True, "organization": "PWRC-ORG",
            "site": "JIMS-SITE", "ap_name": "Garage", "guest_ssid": "JIMSNET_GUEST",
            "dad_ssid": "JIMSNET_DAD_ONLY", "settle_seconds": 1,
            "targets": {
                "guest": {"url": "https://nebula.zyxel.com/#/ssid", "identity": {"css": "#name"},
                          "switch": {"css": "#guest"}, "commit": [{"button": "Save"}]},
                "ethernet": {"url": "https://nebula.zyxel.com/#/ports", "switch": {"css": "#lan"},
                             "commit": [{"button": "OK"}, {"button": "Save"}]}}}


class Progress:
    def __init__(self):
        self.components = {}
        self.message = None
    def update(self, message, **fields):
        self.message = message
    def component(self, key, **fields):
        self.components.setdefault(key, {}).update(fields)
    def check_cancelled(self):
        pass


def test_explicit_states_and_idempotence(controller):
    config = topology()
    for key in ("guest", "ethernet"):
        target = controller.open_control(config, key)
        assert controller.change(target, False)
        controller.open_control(config, key)
        assert controller.state(target["switch"]) is False
        assert controller.change(target, False) is False
        assert controller.page.locator("#dad").is_checked()
        assert controller.change(target, True)
        controller.open_control(config, key)
        assert controller.state(target["switch"]) is True


def test_wrong_ssid_guard(controller):
    config = topology()
    config["guest_ssid"] = "JIMSNET_DAD_ONLY"
    with pytest.raises(UserError, match="identity mismatch"):
        controller.open_control(config, "guest")
    assert controller.page.locator("#dad").is_checked()


def test_reload_detects_unsaved_changes(controller):
    config = topology()
    controller.settings.save(config)
    # A UI mutation with no Save must not pass persistence verification.
    original = controller.change
    # settings.read creates new dictionaries; identify the target by URL.
    def fail_by_url(target, enabled):
        if "ssid" in target["url"]:
            controller.page.locator("#guest").uncheck()
            return True
        return original(target, enabled)
    controller.change = fail_by_url
    progress = Progress()
    with pytest.raises(UserError, match="Could not verify guest"):
        controller.control("off", progress)
    assert progress.components["guest"]["phase"] == "error"
    assert progress.components["ethernet"]["enabled"] is False


def test_both_controls_verified(controller):
    controller.settings.save(topology())
    progress = Progress()
    controller.control("off", progress)
    assert all(item["enabled"] is False for item in progress.components.values())
    assert all(item["phase"] == "verified" for item in progress.components.values())


def test_picker_does_not_activate_switch(controller):
    page = controller.page
    page.goto("https://nebula.zyxel.com")
    page.evaluate(PICKER, "switch")
    page.locator("#guest").click()
    page.wait_for_timeout(650)
    selected = page.evaluate("window.__kidsPick")
    assert controller.state(selected) is True


def test_picker_can_teach_disabled_save(controller):
    page = controller.page
    page.goto("https://nebula.zyxel.com")
    page.locator("#save").evaluate("el => el.disabled=true")
    page.evaluate(PICKER, "button")
    # Real pointer input, not Playwright's actionable-button click helper.
    bounds = page.locator("#save").bounding_box()
    page.mouse.click(bounds["x"]+bounds["width"]/2, bounds["y"]+bounds["height"]/2)
    page.wait_for_timeout(650)
    assert page.evaluate("window.__kidsPick") == {"button": "Save"}
    assert page.evaluate("window.saves || 0") == 0


def test_settings_reject_wrong_network_and_origins(tmp_path):
    settings = Settings(tmp_path)
    for field, value in (("guest_ssid", "JIMSNET_DAD_ONLY"), ("asus_guest_disabled", False)):
        config = topology()
        config[field] = value
        with pytest.raises(ValueError):
            settings.save(config)
    config = topology()
    config["targets"]["guest"]["url"] = "https://nebula.zyxel.com.evil.example/"
    with pytest.raises(ValueError):
        settings.save(config)


def test_guided_setup_teaches_without_changing_flags(controller):
    selections = iter([{"css": "#name"}, {"css": "#guest"}, {"button": "Save"},
                       {"css": "#lan"}, {"button": "OK"}, {"button": "Save"}])
    controller.capture = lambda kind, context: next(selections)

    class SetupProgress(Progress):
        def confirm(self, message, pump):
            path = "ssid" if "SSID settings" in message else "ports"
            controller.page.goto("https://nebula.zyxel.com/#/" + path)

    controller.setup({"organization": "PWRC-ORG", "site": "JIMS-SITE",
                      "ap_name": "Garage", "asus_guest_disabled": True}, SetupProgress())
    config = controller.settings.read()
    assert set(config["targets"]) == {"guest", "ethernet"}
    assert controller.page.evaluate("window.saves || 0") == 0
    assert controller.page.locator("#guest").is_checked()
    assert controller.page.locator("#lan").is_checked()
    assert controller.page.locator("#dad").is_checked()


@pytest.mark.parametrize("header", [
    '<input readonly value="PWRC-ORG"><input readonly value="JIMS-SITE">',
    '<input value="PWRC-ORG"><input value="JIMS-SITE">',
    '<select><option value="org-id" selected>PWRC-ORG</option></select>'
    '<select><option value="site-id" selected>JIMS-SITE</option></select>',
    '<span>PWRC-<b>ORG</b></span><span>JIMS-<b>SITE</b></span>',
    '<div hidden>PWRC-ORG</div><div hidden>JIMS-SITE</div>'
    '<span>PWRC-ORG</span><span>JIMS-SITE</span>',
    '<input readonly value="  PWRC-ORG  "><input readonly value=" JIMS-SITE ">',
])
def test_guard_accepts_visible_dropdown_values_and_text(controller, header):
    controller.page.goto("https://nebula.zyxel.com/#/ssid")
    controller.page.set_content(header)
    controller.guard(topology())


@pytest.mark.parametrize("header", [
    '<div hidden>PWRC-ORG</div><div hidden>JIMS-SITE</div>',
    '<div style="display:none"><input value="PWRC-ORG"><input value="JIMS-SITE"></div>',
    '<select><option selected>OTHER-ORG</option><option>PWRC-ORG</option></select>'
    '<select><option selected>OTHER-SITE</option><option>JIMS-SITE</option></select>',
    '<input type="password" value="PWRC-ORG"><input type="password" value="JIMS-SITE">',
    '<input value="PWRC-ORG"><input value="OTHER-SITE">',
    '<input value="PWRC-ORG-OTHER"><input value="JIMS-SITE">',
    '<div aria-hidden="true"><span>PWRC-ORG</span><span>JIMS-SITE</span></div>',
])
def test_name_match_rejects_hidden_unselected_password_or_wrong_values(controller, header):
    controller.page.goto("https://nebula.zyxel.com/#/ssid")
    controller.page.set_content(header)
    assert controller.page.evaluate(MATCH_SELECTED_NAMES, ["PWRC-ORG", "JIMS-SITE"]) is False


def test_guard_pins_route_ids_after_first_target(controller):
    config = topology()
    scope = "a"*24 + "/" + "b"*24
    config["targets"]["guest"]["url"] = "https://nebula.zyxel.com/cc/ui/index.html#/" + scope + "/access-point/configure/ssid"
    config["targets"]["ethernet"]["url"] = "https://nebula.zyxel.com/cc/ui/index.html#/" + scope + "/access-point/configure/ports"
    controller.page.goto(config["targets"]["ethernet"]["url"])
    controller.guard(config)
    # Identical labels cannot authorize another same-named empty site.
    wrong_scope = "a"*24 + "/" + "c"*24
    controller.page.goto("https://nebula.zyxel.com/cc/ui/index.html#/" + wrong_scope + "/access-point/configure/ports")
    with pytest.raises(UserError, match="different Nebula organization/site"):
        controller.guard(config)
    assert controller.page.locator("#lan").is_checked()


def test_guard_rejects_targets_from_different_sites(controller):
    config = topology()
    config["targets"]["guest"]["url"] = "https://nebula.zyxel.com/#/" + "a"*24 + "/" + "b"*24 + "/ssid"
    config["targets"]["ethernet"]["url"] = "https://nebula.zyxel.com/#/" + "a"*24 + "/" + "c"*24 + "/ports"
    controller.page.goto(config["targets"]["guest"]["url"])
    with pytest.raises(UserError, match="Saved controls belong to different"):
        controller.guard(config)
