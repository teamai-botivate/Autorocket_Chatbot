"""Frontend compatibility with the AutoRocket OS iframe (/workspace/<agent>?token=...), per-user chats and parent logout."""
import re

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-secret")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _get(path):
    from app.main import app

    r = TestClient(app).get(path)
    assert r.status_code == 200, path
    return r.text


def test_assets_are_absolute_so_they_load_at_workspace_path():
    html = _get("/")
    assert re.search(r'href="/style\.css(\?v=[0-9a-f]{10})?"', html) and re.search(r'src="/app\.js(\?v=[0-9a-f]{10})?"', html) and 'src="/vendor/chart.umd.min.js"' in html
    # no relative asset URL may remain (it would resolve to /workspace/... and 404)
    for tag in re.findall(r'(?:src|href)="([^"]+)"', html):
        assert tag.startswith(("/", "#", "http")), tag
    assert "url(" not in _get("/style.css") or not re.search(r"url\((?!['\"]?(?:/|data:|#|http))", _get("/style.css"))


def test_workspace_path_is_normalised_to_the_hash_route():
    js = _get("/app.js")
    assert r"/^\/workspace\/([a-z_]+)\/?$/" in js and "function normalizeUrl" in js and "history.replaceState" in js
    assert js.index("normalizeUrl();") < js.index("token = await getSession()")  # before the token is read
    assert '"#/agent/" + m[1]' in js  # keeps an existing hash, otherwise opens the agent


def test_chats_are_stored_per_user():
    js = _get("/app.js")
    assert 'STORE + ":" + u' in js and "localStorage.getItem(k" in js and "localStorage.setItem(k" in js
    assert "localStorage.getItem(STORE" not in js and "localStorage.setItem(STORE" not in js  # the shared old key is never touched
    assert "if (!k || k !== loadedFor) return;" in js  # never write into another user's key
    assert "loadedFor !== storeKey()" in js  # reload when the signed-in user changes


def test_parent_logout_message_is_origin_checked():
    js = _get("/app.js")
    assert 'e.data.type !== "autorocket:logout"' in js
    assert "e.source !== window.parent && e.source !== window.opener" in js
    body = js[js.index("function signOutLocal"):js.index("window.addEventListener(\"message\"")]
    assert "abortCtl.abort()" in body and "sessionStorage.removeItem(TOKENKEY)" in body and "fetch(" not in body and "location" not in body
    assert "You have been signed out. Open AI Chat again from AutoRocket." in js


def test_layout_survives_small_iframes():
    css = _get("/style.css")
    assert "overflow-x:hidden" in css and "min-width:0" in css and "100dvh" in css
    assert "#workspace{display:flex;flex-direction:column;flex:1;min-height:0}" in css
