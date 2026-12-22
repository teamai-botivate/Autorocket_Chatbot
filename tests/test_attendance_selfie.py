"""Attendance face/selfie lookups: the agents know where the data is, the personal columns are admin-only, links render safely, tables do not break words."""
import json
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from app.policy import Principal, column_allowed

ROOT = Path(__file__).resolve().parent.parent


def test_hr_and_super_agents_know_the_selfie_and_location_columns():
    for k in ("hr", "super"):
        p = json.loads((ROOT / "data" / "agents" / f"{k}.json").read_text(encoding="utf-8"))["persona"]
        for col in ("HrAttendance", "checkInPhotoUrl", "checkOutPhotoUrl", "checkInLatitude"):
            assert col in p, (k, col)
        assert "not" in p.lower() and "face-recognition" in p
    hr = json.loads((ROOT / "data" / "agents" / "hr.json").read_text(encoding="utf-8"))["persona"]
    assert "BiometricPunch" in hr and "markdown link" in hr


def test_selfie_columns_are_admin_only():
    user, admin = Principal("u", "t1234567", "USER"), Principal("u", "t1234567", "ADMIN")
    for col in ("checkInPhotoUrl", "checkOutPhotoUrl", "selfieUrl"):
        assert not column_allowed(col, user) and column_allowed(col, admin)
    assert column_allowed("checkIn", user) and column_allowed("checkInLatitude", user)  # times and places stay normal HR data


def test_prompt_forbids_saying_unavailable_before_looking():
    s = (ROOT / "prompts" / "system.md").read_text(encoding="utf-8")
    assert "before you have looked" in s and "NEW lookup" in s


def _inline(md_text: str) -> str:
    js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    code = js[js.index("function esc(s)"): js.index("function md(src)")]
    prog = code + "\nprocess.stdout.write(inline(" + json.dumps(md_text) + "));"
    return subprocess.run(["node", "-e", prog], capture_output=True, text=True, check=True).stdout


def test_links_render_and_cannot_inject():
    out = _inline("[Check-in selfie](https://files.example.com/a.jpg) and https://x.example.com/p?a=1&b=2 and **bold**")
    assert '<a href="https://files.example.com/a.jpg" target="_blank" rel="noopener noreferrer">Check-in selfie</a>' in out
    assert 'href="https://x.example.com/p?a=1&amp;b=2"' in out and "<b>bold</b>" in out
    evil = _inline('[x](https://a.com/"onmouseover="alert(1))')
    assert '"onmouseover' not in evil and "%22onmouseover" in evil  # the quote is encoded, so no attribute injection
    assert "<a" not in _inline("[x](javascript:alert(1)) <script>alert(1)</script>") and "&lt;script&gt;" in _inline("<script>alert(1)</script>")


def test_tables_scroll_instead_of_breaking_words():
    from app.main import app

    c = TestClient(app)
    js, css = c.get("/app.js").text, c.get("/style.css").text
    assert 'class="tablewrap"' in js and ".tablewrap{overflow-x:auto" in css
    assert "overflow-wrap:normal;word-break:normal" in css
