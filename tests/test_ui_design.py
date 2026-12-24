"""The Soft Modern chat UI: permanent sidebar (all agents + all chats), slim top bar, light/dark, answer actions, SVG icons."""
import json
import re
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings

ROOT = Path(__file__).resolve().parent.parent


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


def test_index_structure_sidebar_topbar_composer():
    html = _get("/")
    head = html.split("</head>")[0]
    assert re.search(r'<script src="/theme\.js(\?v=[0-9a-f]{10})?"></script>', head) and 'data-theme="light"' in html and 'name="color-scheme"' in html
    for i in ("sidebar", "agentNav", "chatsBox", "convList", "search", "newBtn", "who", "whoName", "whoTier", "whoCo", "themeBtn", "collapseBtn",
              "sideClose", "menuBtn", "topAv", "chatTitle", "subtitle", "orgPill", "coChip", "pdfChatBtn", "attachBtn", "fileIn", "input", "micBtn",
              "sendBtn", "stopBtn", "chips", "backdrop", "accessBox"):
        assert f'id="{i}"' in html, i
    assert "AI can make mistakes. Check important figures on the AutoRocket screen. Read-only: nothing is changed." in html
    assert "Backend ready" not in html  # the technical pill is gone (a green dot + "Live data · read-only" tooltip replaces it)
    assert "Live data · read-only" in html
    for emoji in ("📎", "🎤", "🗑", "⬇", "ⓘ"):
        assert emoji not in html and emoji not in _get("/app.js"), emoji  # inline SVG icons everywhere


def test_theme_js_param_storage_and_light_default():
    js = _get("/theme.js")
    assert "theme=(dark|light)" in js and 'sessionStorage.setItem("ar_theme_forced"' in js
    assert js.index("ar_theme_forced") < js.index('localStorage.getItem("ar_theme")')  # URL (OS) > the user's own toggle
    assert "matchMedia" not in js and 't = "light"' in js  # the device/browser dark setting is NOT used: default is light (as the old Boardroom)


def test_app_js_agents_theme_actions():
    js = _get("/app.js")
    for key, short in (("cfo", "CFO"), ("coo", "COO"), ("sales", "Sales"), ("purchase", "Purchase"), ("hr", "HR"), ("strategy", "Strategy"),
                       ("implementer", "Implementer"), ("accountant", "Accountant"), ("super", "Super")):
        assert re.search(rf'\b{key}: \{{ i: "[a-z]+", c1: "#[0-9a-f]{{6}}", c2: "#[0-9a-f]{{6}}", short: "{short}" \}}', js), key
    assert "function setTheme(t, remember)" in js and 'e.data.type !== "autorocket:theme"' in js
    body = js[js.index('e.data.type !== "autorocket:theme"'):]
    assert "e.source !== window.parent && e.source !== window.opener" in body[:400]  # only the parent window may set the theme
    assert 'localStorage.setItem("ar_theme", t)' in js and "remember" in js
    # answer actions: Copy, Regenerate (last answer only, never for a message that had attachments), PDF report, Why this answer?
    assert 'actBtn("copy", "Copy"' in js and 'actBtn("refresh", "Regenerate"' in js and 'actBtn("doc", "Download as PDF"' in js and '"Why this answer?"' in js
    assert "idx === msgs.length - 1" in js and "!(prev.files && prev.files.length)" in js and "async function regenerate(idx)" in js
    assert ".slice(0, 4)" in js and "Hi \" + first" in js  # 3-4 suggestions and a greeting with the first name
    assert "total_ms / 1000).toFixed(1)" in js  # response time next to the agent name
    assert "AI can make mistakes" not in js and "Backend ready" not in js


def test_regenerate_replaces_the_old_answer_only_when_idle():
    js = _get("/app.js")
    body = js[js.index("async function regenerate(idx)"): js.index("function renderMessages()")]
    assert "if (busy || !current) return;" in body and "msgs.splice(idx - 1, 2)" in body and "await stream(text, history, [])" in body


def test_css_theme_layout_and_motion():
    css = _get("/style.css")
    for needle in ('[data-theme="dark"]', ".sidebar{", "@media(max-width:860px)", ".side-collapsed .sidebar{width:76px", "prefers-reduced-motion", "env(safe-area-inset-bottom)",
                   ".agents{display:grid;grid-template-columns:1fr 1fr", ".dlist{flex:1;min-height:140px", ".msg.user", ".act{min-height:44px", ".tablewrap"):
        assert needle in css, needle
    assert ".kpi{" in css and ".thinking.stage" in css and ".assistant .bubble.bare" in css


def _node(js_code: str) -> str:
    return subprocess.run(["node", "-e", js_code], capture_output=True, text=True, check=True).stdout


def test_relative_time_labels():
    js = _get("/app.js")
    code = js[js.index("function relTime(ts)"): js.index("/* ---------- theme")]
    prog = "const NOW=Date.UTC(2026,11,22,10,0,0);Date.now=()=>NOW;" + code + "\nconst m=60000,h=3600000,d=86400000;" + \
        "process.stdout.write(JSON.stringify([relTime(NOW-20000),relTime(NOW-5*m),relTime(NOW-3*h),relTime(NOW-d-h),relTime(0)]));"
    out = json.loads(_node(prog))
    assert out[:4] == ["Just now", "5 min ago", "3 h ago", "Yesterday"] and out[4] == "Just now"
