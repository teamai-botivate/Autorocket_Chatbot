"""Attendance selfies show as small photos in the answer, only from the trusted bucket; every other link stays a text link."""
import json
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import get_settings

ROOT = Path(__file__).resolve().parent.parent
S3 = "https://autorocket-bucket.s3.ap-south-1.amazonaws.com/attendance-photos/checkin/1797937722322-checkin-1797937722322.jpg"


def _inline(text: str) -> str:
    js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    code = js[js.index("function esc(s)"): js.index("function md(src)")]
    return subprocess.run(["node", "-e", code + "\nprocess.stdout.write(inline(" + json.dumps(text) + "));"], capture_output=True, text=True, check=True).stdout


def test_selfie_link_becomes_a_thumbnail_that_still_opens_the_full_photo():
    out = _inline(f"[Check-in selfie]({S3})")
    assert f'<a class="selfie" href="{S3}" target="_blank" rel="noopener noreferrer"' in out
    assert f'<img src="{S3}" alt="Attendance selfie" loading="lazy" referrerpolicy="no-referrer">' in out and "<span>Check-in selfie</span>" in out


def test_other_links_and_other_paths_are_not_turned_into_images():
    assert "<img" not in _inline("[Docs](https://example.com/a.jpg)")
    assert "<img" not in _inline("[Invoice](https://autorocket-bucket.s3.ap-south-1.amazonaws.com/invoices/a.jpg)")
    assert "<img" not in _inline("[x](https://autorocket-bucket.s3.ap-south-1.amazonaws.com/attendance-photos/a.exe)")
    evil = _inline('[x](https://a.amazonaws.com/attendance-photos/p.jpg"onerror="alert(1))')
    assert '"onerror' not in evil and "<script" not in evil


def test_csp_allows_images_only_from_the_trusted_bucket(monkeypatch):
    from app.main import app

    c = TestClient(app)
    csp = c.get("/health").headers["Content-Security-Policy"]
    img = [d for d in csp.split(";") if d.strip().startswith("img-src")][0]
    assert img.split() == ["img-src", "'self'", "data:", "https://autorocket-bucket.s3.ap-south-1.amazonaws.com"]
    monkeypatch.setenv("IMAGE_HOSTS", "cdn.example.com, bad host!, evil.com/path")
    get_settings.cache_clear()
    img = [d for d in c.get("/health").headers["Content-Security-Policy"].split(";") if d.strip().startswith("img-src")][0]
    assert "https://cdn.example.com" in img and "bad" not in img and "path" not in img
    get_settings.cache_clear()


def test_selfie_caption_is_hidden_inside_tables_so_it_cannot_overlap_the_next_column():
    css = TestClient(__import__("app.main", fromlist=["app"]).app).get("/style.css").text
    assert ".bubble td a.selfie span{display:none}" in css
