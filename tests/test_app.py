import re
import time

from conftest import PASSWORD, login
from kidsnet import create_app


def finish(client):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        state = client.get("/api/status").get_json()
        if state["job"]["state"] not in {"queued", "running"}:
            return state
        time.sleep(0.02)
    raise AssertionError("Job did not finish")


def test_authentication_is_required(client):
    assert client.get("/").status_code == 302
    assert client.get("/api/status").status_code == 401


def test_login_and_cookie_guards(client):
    login(client)
    response = client.get("/")
    assert response.status_code == 200
    assert "JIMSNET_DAD_ONLY" in response.text
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "script-src 'self'" in response.headers["Content-Security-Policy"]
    assert response.headers["Cache-Control"] == "no-store"


def test_csrf_required_for_all_actions(authenticated):
    client, headers = authenticated
    assert client.post("/api/jobs", json={"action": "off"}).status_code == 403
    assert client.post("/logout").status_code == 403
    assert client.post("/api/jobs", json={"action": "check"}, headers=headers).status_code == 202


def test_cross_origin_rejected(authenticated):
    client, headers = authenticated
    response = client.post("/api/jobs", json={"action": "off"},
                           headers={**headers, "Origin": "https://evil.example"})
    assert response.status_code == 403


def test_opaque_origin_is_not_trusted(authenticated):
    client, headers = authenticated
    response = client.post("/api/jobs", json={"action": "off"},
                           headers={**headers, "Origin": "null"})
    assert response.status_code == 403


def test_untrusted_host_rejected(client):
    assert client.get("/login", base_url="http://evil.example").status_code == 400


def test_login_throttled(client):
    for index in range(6):
        page = client.get("/login")
        token = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        response = client.post("/login", data={"csrf_token": token, "password": "wrong"})
    assert response.status_code == 429


def test_unsafe_get_cannot_control_network(authenticated):
    client, _ = authenticated
    assert client.get("/api/jobs").status_code == 405
    assert client.get("/off").status_code == 404


def test_invalid_action_and_body(authenticated):
    client, headers = authenticated
    for data in ({"action": "shell"}, {"action": []}, [], {"action": "setup", "settings": []}):
        assert client.post("/api/jobs", json=data, headers=headers).status_code == 400


def test_demo_off_on_status_and_busy_guard(authenticated):
    client, headers = authenticated
    response = client.post("/api/jobs", json={"action": "off"}, headers=headers)
    assert response.status_code == 202
    assert client.post("/api/jobs", json={"action": "on"}, headers=headers).status_code == 409
    state = finish(client)
    assert state["job"]["state"] == "succeeded"
    assert all(v["enabled"] is False for v in state["components"].values())
    assert client.post("/api/jobs", json={"action": "on"}, headers=headers).status_code == 202
    state = finish(client)
    assert all(v["enabled"] is True for v in state["components"].values())


def test_logout_clears_session(authenticated):
    client, headers = authenticated
    assert client.post("/logout", headers=headers).status_code == 302
    assert client.get("/api/status").status_code == 401


def test_real_mode_requires_setup(tmp_path):
    app = create_app(tmp_path, password=PASSWORD)
    try:
        client = app.test_client()
        token = login(client)
        assert client.post("/api/jobs", json={"action": "off"},
                           headers={"X-CSRF-Token": token}).status_code == 409
    finally:
        app.extensions["kidsnet_jobs"].close()


def test_runtime_secrets_not_returned(authenticated):
    client, _ = authenticated
    text = client.get("/api/status").text
    assert "password_hash" not in text
    assert "browser-profile" not in text
    assert PASSWORD not in text
