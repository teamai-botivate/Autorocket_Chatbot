"""A deploy must never leave a browser with a new page and an old cached style.css/app.js (half-styled chat inside the OS popup)."""
import re

from fastapi.testclient import TestClient


def _c():
    from app.main import app

    return TestClient(app)


def test_index_carries_a_content_version_on_its_assets_and_is_never_cached():
    c = _c()
    for path in ("/", "/index.html", "/workspace", "/workspace/hr"):
        r = c.get(path)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store", path
        for a in ("theme.js", "style.css", "app.js"):
            assert re.search(r'(src|href)="/' + re.escape(a) + r'\?v=[0-9a-f]{10}"', r.text), (path, a)
    v = lambda t: set(re.findall(r"\?v=([0-9a-f]{10})", t))  # noqa: E731
    assert len(v(c.get("/").text)) == 1 and v(c.get("/").text) == v(c.get("/workspace/cfo").text)  # one version for all three assets


def test_assets_revalidate_instead_of_living_in_a_stale_cache():
    c = _c()
    for path in ("/style.css", "/app.js", "/theme.js"):
        r = c.get(path)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache", path
    assert c.get("/health").status_code == 200  # JSON API untouched
