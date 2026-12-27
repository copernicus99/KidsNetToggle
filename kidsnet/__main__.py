"""Windows-friendly entry point; no debug server or reloader."""
from __future__ import annotations

import argparse
import getpass
import os
from pathlib import Path

from . import create_app, set_password
from .config import default_data_dir


def main():
    parser = argparse.ArgumentParser(description="Local KidsNetToggle web app")
    parser.add_argument("--port", type=int, default=5057)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--allowed-host", action="append", default=[])
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--set-password", action="store_true")
    args = parser.parse_args()
    directory = args.data_dir or default_data_dir()
    if args.demo:
        directory = directory / "demo"
    if args.host not in {"127.0.0.1", "localhost", "::1"} and not args.allowed_host:
        parser.error("For LAN access, also specify --allowed-host with the laptop's IP or hostname.")
    if args.set_password or not (directory / "auth.json").exists():
        print("Set a password for this local app, separate from Nebula and Wi-Fi.")
        password = getpass.getpass("App password (at least 12 characters): ")
        if password != getpass.getpass("Confirm app password: "):
            parser.error("Passwords did not match.")
        try:
            set_password(directory, password)
        except ValueError as exc:
            parser.error(str(exc))
        if args.set_password:
            print("App password updated. Existing app sessions were signed out.")
            return
    allowed = ["localhost", "127.0.0.1", "[::1]", *args.allowed_host]
    app = create_app(directory, demo=args.demo, trusted_hosts=allowed)
    print(f"Open http://localhost:{args.port} on this laptop.")
    print("DEMO: no network changes." if args.demo else "Stay connected to JIMSNET_DAD_ONLY.")
    print("Keep this window open. Press Ctrl+C to stop.")
    from waitress import serve
    try:
        serve(app, host=args.host, port=args.port, threads=4)
    finally:
        app.extensions["kidsnet_jobs"].close()


if __name__ == "__main__":
    main()
