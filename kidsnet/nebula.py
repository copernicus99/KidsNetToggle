"""Nebula UI adapter. Every browser call is made on the single job thread."""
from __future__ import annotations

import os
import re
import time
from urllib.parse import urlsplit

from .config import Settings, is_nebula_url
from .jobs import Cancelled, UserError, now
from .selectors import MATCH_SELECTED_NAMES, PICKER, READ_STATE


class Nebula:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.playwright = None
        self.browser = None
        self.page = None

    def start(self):
        if self.page and not self.page.is_closed():
            return
        self.close()
        from playwright.sync_api import sync_playwright
        self.playwright = sync_playwright().start()
        options = {"headless": False, "viewport": {"width": 1400, "height": 950},
                   "accept_downloads": False}
        channel = os.environ.get("KIDSNET_BROWSER_CHANNEL")
        if channel in {"chrome", "msedge"}:
            options["channel"] = channel
        try:
            self.browser = self.playwright.chromium.launch_persistent_context(
                str(self.settings.directory / "browser-profile"), **options)
            self.page = self.browser.pages[0] if self.browser.pages else self.browser.new_page()
            self.page.set_default_timeout(15000)
            self.page.on("dialog", lambda d: d.accept() if d.type in {"alert", "confirm"} else d.dismiss())
        except Exception:
            self.close()
            raise UserError("Could not open the automation browser. Close other KidsNetToggle "
                            "instances and run Install.cmd to install Chromium.") from None

    def close(self):
        for item in (self.browser, self.playwright):
            if item:
                try:
                    item.close() if item is self.browser else item.stop()
                except Exception:
                    pass
        self.browser = self.playwright = self.page = None

    def pump(self, milliseconds):
        if self.page:
            self.page.wait_for_timeout(milliseconds)
        else:
            time.sleep(milliseconds / 1000)

    def locate(self, spec):
        loc = (self.page.get_by_role("button", name=spec["button"], exact=True)
               if "button" in spec else self.page.locator(spec["css"]))
        loc.first.wait_for(state="attached", timeout=15000)
        if loc.count() != 1:
            raise UserError("A taught control is ambiguous. No guessed control was clicked; rerun setup.")
        return loc

    def state(self, spec):
        try:
            state = self.locate(spec).evaluate(READ_STATE)
        except Exception:
            raise UserError("Cannot read the taught switch. Sign in or rerun setup.") from None
        if type(state) is not bool:
            raise UserError("The control does not expose an enabled state.")
        return state

    @staticmethod
    def url_scope(url):
        """Read Nebula's organization/site IDs without guessing from names."""
        if not is_nebula_url(url):
            return None
        parts = urlsplit(url).fragment.strip("/").split("/")
        if len(parts) >= 2 and all(re.fullmatch(r"[0-9a-fA-F]{24}", p) for p in parts[:2]):
            return tuple(p.lower() for p in parts[:2])
        return None

    def guard(self, config):
        if not is_nebula_url(self.page.url):
            raise UserError("Sign in to Nebula using Open Nebula login, then retry.")
        # After the first target is taught, route IDs prevent a same-named
        # organization/site from satisfying the guard on subsequent pages.
        scopes = {
            scope for target in config.get("targets", {}).values()
            if (scope := self.url_scope(target.get("url", ""))) is not None
        }
        if len(scopes) > 1:
            raise UserError("Saved controls belong to different Nebula sites. Rerun guided setup.")
        if scopes and self.url_scope(self.page.url) not in scopes:
            raise UserError("The automation tab is on a different Nebula organization/site. "
                            "Select the site used when teaching the controls, or rerun setup.")
        try:
            # Dropdown labels may be readonly input values, native selected
            # options, or ordinary text. Hidden menu options must not count.
            self.page.wait_for_function(
                MATCH_SELECTED_NAMES,
                arg=[config["organization"], config["site"]], timeout=20000)
        except Exception:
            raise UserError("Cannot confirm the organization/site in the automation browser tab. "
                            "Select the expected organization and site in that tab; check that "
                            "the names in KidsNetToggle match, then rerun guided setup.") from None

    def open_control(self, config, key):
        target = config["targets"][key]
        if not is_nebula_url(target["url"]):
            raise UserError("Invalid saved control URL. Rerun setup.")
        self.page.goto(target["url"], wait_until="domcontentloaded", timeout=60000)
        # A hash-only SPA navigation can retain unsaved form state. Reload to
        # read persisted cloud configuration rather than an in-memory switch.
        self.page.reload(wait_until="domcontentloaded", timeout=60000)
        self.guard(config)
        if key == "ethernet":
            self.open_ap(config)
        else:
            identity = self.locate(target["identity"])
            if identity.input_value() != config["guest_ssid"]:
                raise UserError("Guest SSID identity mismatch. Dad Only was not changed. Rerun setup.")
        self.locate(target["switch"])
        return target

    def open_ap(self, config):
        rows = self.page.get_by_role("row").filter(
            has=self.page.get_by_text(config["ap_name"], exact=True))
        rows.first.wait_for(state="visible", timeout=15000)
        if rows.count() != 1:
            raise UserError("Cannot uniquely identify the AP row. No LAN port was changed.")
        rows.click()

    def capture(self, kind, context):
        self.page.bring_to_front()
        self.page.evaluate(PICKER, kind)
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            context.check_cancelled()
            result = self.page.evaluate("window.__kidsPick || null")
            if result:
                self.pump(650)  # Wait until the swallowed selection-click ends.
                if "error" in result:
                    raise UserError(result["error"])
                self.locate(result)
                return result
            self.pump(100)
        raise UserError("Selection timed out. Start setup again when ready.")

    def setup(self, payload, context):
        if not payload.get("asus_guest_disabled"):
            raise UserError("Disable ASUS guest broadcasts on every band before setup.")
        config = {"version": 1, "asus_guest_disabled": True,
                  "guest_ssid": "JIMSNET_GUEST", "dad_ssid": "JIMSNET_DAD_ONLY",
                  "organization": str(payload.get("organization", "")).strip(),
                  "site": str(payload.get("site", "")).strip(),
                  "ap_name": str(payload.get("ap_name", "Garage")).strip(),
                  "settle_seconds": 120, "targets": {}}
        if not all(config[k] for k in ("organization", "site", "ap_name")):
            raise UserError("Enter the organization, site and AP name exactly as shown in Nebula.")
        self.page.goto("https://nebula.zyxel.com", wait_until="domcontentloaded")
        context.confirm("In the automation browser, sign in and open Configure → Access points → "
                        "SSID settings. Use simple mode and find JIMSNET_GUEST. "
                        "Leave settings unchanged, then press Continue here.", self.pump)
        self.guard(config)
        guest = {"url": self.page.url, "commit": []}
        context.update("In the automation browser, click the NAME field containing JIMSNET_GUEST. "
                       "The blue-banner selection click does not activate a control.")
        guest["identity"] = self.capture("identity field", context)
        if self.locate(guest["identity"]).input_value() != config["guest_ssid"]:
            raise UserError("Select the name field for JIMSNET_GUEST, never Dad Only or a password field.")
        context.update("Click JIMSNET_GUEST's Enabled switch in the automation browser.")
        guest["switch"] = self.capture("switch", context)
        initial_guest = self.state(guest["switch"])
        context.update("Click the main Save button to teach its location. It will NOT save a change.")
        guest["commit"] = [self.capture("button", context)]
        config["targets"]["guest"] = guest
        self.open_control(config, "guest")
        if self.state(guest["switch"]) != initial_guest:
            raise UserError("Guest state changed during setup. Inspect Nebula before continuing.")
        context.confirm("Now open Configure → Access points → AP & port settings in the automation "
                        "browser. Scroll to the AP table; leave the edit dialog CLOSED. "
                        "Press Continue here when ready.", self.pump)
        self.guard(config)
        ethernet = {"url": self.page.url, "commit": []}
        self.open_ap(config)
        context.update("In the AP dialog, click LAN1's Enabled switch. Select the output switch, "
                       "not a lock/override switch. If locked, cancel setup, enable its per-AP "
                       "override manually, save the current state and rerun setup.")
        ethernet["switch"] = self.capture("switch", context)
        initial_lan = self.state(ethernet["switch"])
        context.update("Click OK in the AP dialog to teach its location. No switch was changed.")
        ok = self.capture("button", context)
        ethernet["commit"].append(ok)
        self.locate(ok).click()
        context.update("Click the main page Save button to teach its location. This click will not save.")
        ethernet["commit"].append(self.capture("button", context))
        config["targets"]["ethernet"] = ethernet
        self.open_control(config, "ethernet")
        if self.state(ethernet["switch"]) != initial_lan:
            raise UserError("LAN1 state changed during setup. Inspect Nebula before continuing.")
        context.check_cancelled()
        self.settings.save(config)
        context.component("guest", enabled=initial_guest, phase="read", checked_at=now())
        context.component("ethernet", enabled=initial_lan, phase="read", checked_at=now())
        context.update("Setup saved. Check status, then test Kids OFF and ON from a kids Wi-Fi "
                       "device and an Ethernet PC. Dad Only should remain online.")

    def change(self, target, enabled):
        if self.state(target["switch"]) == enabled:
            return False
        control = self.locate(target["switch"])
        if control.evaluate("el => el.matches('input[type=checkbox]')") and control.is_visible():
            control.set_checked(enabled, timeout=10000)
        else:
            self.locate({"css": target["switch"].get("hit", target["switch"]["css"])}).click()
        deadline = time.monotonic() + 10
        while self.state(target["switch"]) != enabled:
            if time.monotonic() > deadline:
                raise UserError("The enabled switch did not change. Check per-AP override/edit permissions.")
            self.pump(100)
        for commit in target["commit"]:
            self.locate(commit).click()
        return True

    def control(self, action, context):
        config = self.settings.read()
        if not config:
            raise UserError("Run guided setup before controlling the network.")
        desired = action == "on"
        failures = []
        for key in ("guest", "ethernet"):
            context.check_cancelled()
            context.update(f"{'Reading' if action == 'check' else 'Updating'} {key} control…")
            context.component(key, enabled=None, phase="reading" if action == "check" else "updating")
            try:
                target = self.open_control(config, key)
                if action == "check":
                    context.component(key, enabled=self.state(target["switch"]),
                                      phase="read", checked_at=now())
                else:
                    self.change(target, desired)
                    context.component(key, enabled=None, phase="submitted")
            except Cancelled:
                raise
            except Exception:
                failures.append(key)
                context.component(key, enabled=None, phase="error", checked_at=now())
        if action != "check":
            context.update("Changes submitted. Waiting up to two minutes before checking saved settings…")
            deadline = time.monotonic() + config.get("settle_seconds", 120)
            while time.monotonic() < deadline:
                context.check_cancelled()
                self.pump(min(250, max(1, int((deadline-time.monotonic())*1000))))
            for key in ("guest", "ethernet"):
                context.check_cancelled()
                if key in failures:
                    continue
                try:
                    target = self.open_control(config, key)
                    if self.state(target["switch"]) != desired:
                        raise UserError("Saved setting mismatch.")
                    context.component(key, enabled=desired, phase="verified", checked_at=now())
                except Exception:
                    failures.append(key)
                    context.component(key, enabled=None, phase="error", checked_at=now())
        if failures:
            raise UserError("Could not verify " + ", ".join(failures) + ". Check Nebula login/setup "
                            "and both controls manually. Other submitted changes remain in effect; "
                            "no automatic rollback was performed.")
        context.update("Both saved settings " + ("read." if action == "check" else "verified.") +
                       " This checks cloud configuration, not live internet reachability or AP synchronization.")

    def execute(self, action, payload, context):
        self.start()
        if action == "login":
            self.page.goto("https://nebula.zyxel.com", wait_until="domcontentloaded")
            self.page.bring_to_front()
            context.update("Nebula browser opened on the Windows laptop. Sign in there, select the "
                           "correct organization/site, then run guided setup or Check status.")
        elif action == "setup":
            self.setup(payload, context)
        else:
            self.control(action, context)


class DemoNebula:
    """In-memory simulation. Never imports Playwright or contacts a network."""
    def __init__(self, settings):
        self.settings = settings
        self.enabled = {"guest": True, "ethernet": True}

    def pump(self, milliseconds):
        time.sleep(milliseconds / 1000)

    def close(self):
        pass

    def execute(self, action, payload, context):
        if action in {"login", "setup"}:
            context.update("Demo mode: no Nebula sign-in or physical network changes.")
            return
        for key in self.enabled:
            context.check_cancelled()
            context.component(key, enabled=None, phase="updating")
            self.pump(150)
            if action != "check":
                self.enabled[key] = action == "on"
            context.component(key, enabled=self.enabled[key], phase="simulated", checked_at=now())
        context.update("Demo completed. Your real network was not changed.")
