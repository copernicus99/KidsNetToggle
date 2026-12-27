import re

import pytest
from playwright.sync_api import sync_playwright

from kidsnet import create_app

PASSWORD = "local-test-password-42"


@pytest.fixture(scope="session")
def browser():
    # One sync Playwright driver per test thread, with no nested event loops.
    with sync_playwright() as p:
        instance = p.chromium.launch(headless=True)
        yield instance
        instance.close()


@pytest.fixture
def app(tmp_path):
    app = create_app(tmp_path, demo=True, password=PASSWORD)
    app.config.update(TESTING=True)
    yield app
    app.extensions["kidsnet_jobs"].close()


@pytest.fixture
def client(app):
    return app.test_client()


def login(client):
    response = client.get("/login")
    token = re.search(r'name="csrf_token" value="([^"]+)"', response.text).group(1)
    response = client.post("/login", data={"csrf_token": token, "password": PASSWORD})
    assert response.status_code == 302
    with client.session_transaction() as state:
        return state["csrf"]


@pytest.fixture
def authenticated(client):
    return client, {"X-CSRF-Token": login(client)}
