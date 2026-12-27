"""Authenticated local Flask dashboard for KidsNetToggle."""
from __future__ import annotations

import atexit
import hmac
import json
import secrets
import threading
import time
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .config import Settings, atomic_json, default_data_dir
from .jobs import BusyError, JobManager
from .nebula import DemoNebula, Nebula


def set_password(directory: Path, password: str) -> None:
    if len(password) < 12:
        raise ValueError("Use an app password of at least 12 characters.")
    path = Path(directory) / "auth.json"
    # Rotating the session secret also signs out existing app sessions.
    atomic_json(path, {"password_hash": generate_password_hash(password),
                       "secret": secrets.token_hex(32)})


def create_app(data_dir=None, *, demo=False, manager=None, password=None, trusted_hosts=None):
    directory = Path(data_dir) if data_dir else default_data_dir()
    if password is not None:
        set_password(directory, password)
    auth_path = directory / "auth.json"
    if not auth_path.exists():
        raise RuntimeError("Run python -m kidsnet to set the local app password first.")
    auth = json.loads(auth_path.read_text(encoding="utf-8"))
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=auth["secret"], SESSION_COOKIE_NAME="kidsnet_session",
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8), MAX_CONTENT_LENGTH=16384,
        TRUSTED_HOSTS=trusted_hosts or ["localhost", "127.0.0.1", "[::1]"])
    settings = Settings(directory)
    jobs = manager or JobManager(lambda: (DemoNebula(settings) if demo else Nebula(settings)))
    app.extensions.update(kidsnet_jobs=jobs, kidsnet_settings=settings)
    atexit.register(jobs.close)
    failures = {}
    failure_lock = threading.Lock()

    def csrf():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return session["csrf"]

    app.jinja_env.globals["csrf_token"] = csrf

    @app.before_request
    def protect():
        # Preserve routing errors, including an untrusted Host, before trying
        # to build a login redirect without a valid URL adapter.
        if request.routing_exception is not None:
            raise request.routing_exception
        if request.method == "POST":
            supplied = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token", "")
            expected = session.get("csrf", "")
            if not expected or not hmac.compare_digest(expected.encode(), supplied.encode()):
                return jsonify(error="Page expired. Reload and sign in again."), 403
            origin = request.headers.get("Origin")
            if origin and origin != request.host_url.rstrip("/"):
                return jsonify(error="Cross-origin requests are not allowed."), 403
        if request.endpoint not in {"login", "static"} and not session.get("authenticated"):
            if request.path.startswith("/api/"):
                return jsonify(error="Sign in to KidsNetToggle first."), 401
            return redirect(url_for("login"))

    @app.after_request
    def headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        # no-referrer makes browser form POSTs send Origin:null, which would
        # correctly fail our origin guard even for the local login form.
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
            "form-action 'self'; base-uri 'none'")
        return response

    @app.route("/login", methods=["GET", "POST"])
    def login():
        error = None
        if request.method == "POST":
            address = request.remote_addr or "local"
            moment = time.monotonic()
            with failure_lock:
                # Bounded lifetime and size; ignore untrusted forwarding headers.
                for key in list(failures):
                    if moment - failures[key][0] > 60:
                        failures.pop(key)
                attempts = failures.get(address, (moment, 0))
                limited = attempts[1] >= 5
            if limited:
                return render_template("login.html", error="Too many attempts. Try again in a minute."), 429
            if check_password_hash(auth["password_hash"], request.form.get("password", "")):
                session.clear()
                session["authenticated"] = True
                session.permanent = True
                csrf()
                with failure_lock:
                    failures.pop(address, None)
                return redirect(url_for("index"))
            with failure_lock:
                if len(failures) >= 256:
                    failures.clear()
                failures[address] = (attempts[0], attempts[1] + 1)
            error = "Incorrect app password."
        return render_template("login.html", error=error), 401 if error else 200

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.get("/")
    def index():
        return render_template("index.html", demo=demo)

    @app.get("/api/status")
    def status():
        try:
            config = settings.public()
            if demo:
                config.update(configured=True, ap_name="Garage (demo)")
            error = None
        except (ValueError, TypeError, KeyError, json.JSONDecodeError):
            config = {"configured": False}
            error = "Saved setup is invalid. Run guided setup again."
        return jsonify(**jobs.snapshot(), configuration=config, demo=demo, configuration_error=error)

    @app.post("/api/jobs")
    def start_job():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify(error="Send a JSON object."), 400
        action = body.get("action")
        if not isinstance(action, str) or action not in {"login", "setup", "check", "off", "on"}:
            return jsonify(error="Unknown action."), 400
        payload = body.get("settings", {})
        if not isinstance(payload, dict):
            return jsonify(error="Invalid setup fields."), 400
        if action in {"check", "on", "off"} and not demo:
            try:
                if not settings.read():
                    return jsonify(error="Run guided setup first."), 409
            except (ValueError, TypeError, KeyError, json.JSONDecodeError):
                return jsonify(error="Saved setup is invalid. Rerun guided setup."), 409
        try:
            job_id = jobs.submit(action, payload)
        except BusyError as exc:
            return jsonify(error=str(exc)), 409
        return jsonify(id=job_id), 202

    @app.post("/api/jobs/<job_id>/<signal>")
    def signal_job(job_id, signal):
        if signal not in {"continue", "cancel"}:
            return jsonify(error="Unknown job control."), 400
        try:
            jobs.signal(job_id, signal)
        except ValueError as exc:
            return jsonify(error=str(exc)), 409
        return jsonify(ok=True)

    return app
