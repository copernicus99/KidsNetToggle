"""Local configuration. Browser sessions and app credentials never enter Git."""
from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import urlsplit


def default_data_dir() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / ".local/share")))
    return base / "KidsNetToggle"


def atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2), encoding="utf-8")
    try:
        temporary.chmod(0o600)
    except OSError:
        pass  # On Windows the user's profile-directory ACL controls access.
    temporary.replace(path)


def is_nebula_url(url: str) -> bool:
    u = urlsplit(url)
    return (u.scheme == "https" and u.hostname == "nebula.zyxel.com"
            and u.port in (None, 443) and not u.username and not u.password)


class Settings:
    def __init__(self, directory: Path):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / "topology.json"

    def read(self) -> dict | None:
        if not self.path.exists():
            return None
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.validate(data)
        return data

    def save(self, data: dict) -> None:
        self.validate(data)
        atomic_json(self.path, data)

    @staticmethod
    def validate(data: dict) -> None:
        if data.get("version") != 1 or not data.get("asus_guest_disabled"):
            raise ValueError("Confirm ASUS guest broadcasts are disabled before setup.")
        if data.get("dad_ssid") != "JIMSNET_DAD_ONLY":
            raise ValueError("Dad Only identity must remain JIMSNET_DAD_ONLY.")
        if data.get("guest_ssid") != "JIMSNET_GUEST":
            raise ValueError("This app controls only JIMSNET_GUEST.")
        for key in ("organization", "site", "ap_name"):
            if not isinstance(data.get(key), str) or not data[key].strip():
                raise ValueError(f"Missing {key}.")
        if not 1 <= int(data.get("settle_seconds", 120)) <= 300:
            raise ValueError("Apply wait must be between 1 and 300 seconds.")
        if set(data.get("targets", {})) != {"guest", "ethernet"}:
            raise ValueError("Both guest and Ethernet controls must be taught.")
        for key, target in data["targets"].items():
            if not is_nebula_url(target.get("url", "")):
                raise ValueError("Control URLs must be on https://nebula.zyxel.com.")
            if not target.get("switch", {}).get("css"):
                raise ValueError("Missing enabled switch.")
            expected_buttons = 1 if key == "guest" else 2
            if len(target.get("commit", [])) != expected_buttons:
                raise ValueError("Missing Save/OK controls.")
            if key == "guest" and not target.get("identity", {}).get("css"):
                raise ValueError("Missing guest SSID identity field.")

    def public(self) -> dict:
        data = self.read()
        if not data:
            return {"configured": False, "guest_ssid": "JIMSNET_GUEST",
                    "dad_ssid": "JIMSNET_DAD_ONLY", "ap_name": "Garage"}
        return {"configured": True, **{k: data[k] for k in (
            "organization", "site", "ap_name", "guest_ssid", "dad_ssid", "settle_seconds")}}
