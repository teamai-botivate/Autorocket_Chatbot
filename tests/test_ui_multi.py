"""UI hooks for AutoRocket's "All Companies" (organisation) view. Real-browser behaviour is not covered here."""
from fastapi.testclient import TestClient


def _get(path):
    from app.main import app

    return TestClient(app).get(path).text


def test_index_has_org_pill_before_status_pill():
    html = _get("/")
    assert 'id="orgPill"' in html and 'id="orgTag"' in html and "hidden" in html.split('id="orgPill"')[1].split(">")[0]
    assert html.index('id="orgPill"') < html.index('id="modelTag"')


def test_js_multi_company_hooks():
    js = _get("/app.js")
    for hook in ("function multiInfo", "function applyMulti", "multi_company", "All Companies", "multi-note", "company switcher",
                 '$("orgPill").hidden = true'):
        assert hook in js, hook
    # single-company behaviour untouched: the plain company name path still exists in who line, access panel and report header
    assert 'company ? " · " + company' in js and '"Company: " + (company ||' in js and '(company || "Company")' in js
    # report header uses the organisation label + names in multi mode
    assert "multiInfo(meta).names.join" in js


def test_css_for_pill_note_and_company_sections():
    css = _get("/style.css")
    for sel in (".org-pill", ".multi-note", ".bubble h4~h4", ".bubble h3~h3", ".bubble h5~h5"):
        assert sel in css, sel


def test_accountant_409_path_shows_detail():
    js = _get("/app.js")
    # the chat request surfaces j.detail (the 409 text) in the thrown error, which is shown in the status line and the chat bubble
    assert "j.detail || j.message || m" in js
    assert "live.error = true; live.content = live.content || e.message; $(\"status\").textContent = e.message" in js
