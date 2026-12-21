"""Voice (AssemblyAI mocked), attachments, access tiers and the report/voice/attach UI hooks."""
import asyncio
import base64
import io
import json
import time
from types import SimpleNamespace as NS

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient

import app.agent as agent
from app import attach, voice
from app.config import get_settings
from app.policy import Principal, access_summary

from test_api import Block, SECRET, TENANT, fake_client, token  # noqa: F401  (fixtures: env is autouse in test_api only)


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("DEMO_ACCESS_KEY", "k")
    monkeypatch.setenv("ASSEMBLYAI_API_KEY", "aai-test")
    get_settings.cache_clear()
    monkeypatch.setattr(voice, "POLL_EVERY", 0)
    yield
    get_settings.cache_clear()


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


# ---------- voice ----------
def _aai(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_transcribe_happy_path_and_key_header():
    asyncio.run(_happy())


async def _happy():
    seen = []

    def h(req):
        seen.append((req.method, req.url.path, req.headers.get("authorization")))
        if req.url.path == "/v2/upload":
            return httpx.Response(200, json={"upload_url": "https://cdn/x"})
        if req.url.path == "/v2/transcript" and req.method == "POST":
            body = json.loads(req.content)
            assert body["language_detection"] is True and body["audio_url"] == "https://cdn/x"
            return httpx.Response(200, json={"id": "t1"})
        return httpx.Response(200, json={"status": "completed", "text": "kitne employees active hain"})

    async with _aai(h) as c:
        assert await voice.transcribe(b"x" * 2000, c) == "kitne employees active hain"
    assert all(a == "aai-test" for _, _, a in seen)


def test_transcribe_retries_without_models_and_handles_errors():
    asyncio.run(_retry())


async def _retry():
    n = {"post": 0}

    def h(req):
        if req.url.path == "/v2/upload":
            return httpx.Response(200, json={"upload_url": "u"})
        if req.method == "POST":
            n["post"] += 1
            return httpx.Response(400, json={}) if n["post"] == 1 else httpx.Response(200, json={"id": "t"})
        return httpx.Response(200, json={"status": "error"})

    async with _aai(h) as c:
        with pytest.raises(voice.VoiceError):
            await voice.transcribe(b"x" * 2000, c)
    assert n["post"] == 2  # retried once without speech_models
    with pytest.raises(voice.VoiceError):
        await voice.transcribe(b"tiny")
    async with _aai(lambda r: httpx.Response(500)) as c:
        with pytest.raises(voice.VoiceError) as e:
            await voice.transcribe(b"x" * 2000, c)
        assert "aai-test" not in str(e.value)


def test_transcribe_endpoint_auth_and_config(monkeypatch):
    from app.main import app

    c = TestClient(app)
    assert c.post("/api/transcribe", content=b"x" * 2000).status_code == 401
    async def fake(audio, client=None):
        return "hello"
    monkeypatch.setattr(voice, "transcribe", fake)
    r = c.post("/api/transcribe", content=b"x" * 2000, headers={"Authorization": "Bearer " + token("USER")})
    assert r.status_code == 200 and r.json() == {"text": "hello"}
    monkeypatch.setenv("ASSEMBLYAI_API_KEY", "")
    get_settings.cache_clear()
    assert c.post("/api/transcribe", content=b"x" * 2000, headers={"Authorization": "Bearer " + token("USER")}).status_code == 503
    assert c.get("/api/meta", headers={"Authorization": "Bearer " + token()}).json()["voice"] is False


# ---------- attachments ----------
def test_attach_blocks_by_type():
    pdf = {"name": "a.pdf", "mime": "application/pdf", "data": b64(b"%PDF-1.4 x")}
    img = {"name": "p.png", "mime": "image/png", "data": b64(b"\x89PNG....")}
    csv = {"name": "d.csv", "mime": "text/csv", "data": b64("name,amt\nA,5\n".encode())}
    blocks, names = attach.to_blocks([pdf, img, csv], "compare")
    kinds = [b["type"] for b in blocks]
    assert "document" in kinds and "image" in kinds and kinds[-1] == "text" and blocks[-1]["text"] == "compare"
    assert names == ["a.pdf", "p.png", "d.csv"] and any("name,amt" in b.get("text", "") for b in blocks)


def test_attach_xlsx_is_read_as_text():
    from openpyxl import Workbook

    wb = Workbook(); ws = wb.active; ws.append(["vendor", "amount"]); ws.append(["Tata", 500])
    buf = io.BytesIO(); wb.save(buf)
    blocks, _ = attach.to_blocks([{"name": "v.xlsx", "mime": "", "data": b64(buf.getvalue())}], "q")
    assert "vendor,amount" in blocks[0]["text"] and "Tata,500" in blocks[0]["text"]


@pytest.mark.parametrize("f,msg", [
    ({"name": "x.exe", "mime": "application/octet-stream", "data": b64(b"MZ12")}, "not supported"),
    ({"name": "x.pdf", "mime": "application/pdf", "data": b64(b"not a pdf")}, "PDF"),
    ({"name": "x.txt", "mime": "text/plain", "data": "!!!notbase64"}, "could not be read"),
    ({"name": "x.txt", "mime": "text/plain", "data": ""}, "empty"),
])
def test_attach_rejects_bad_files(f, msg):
    with pytest.raises(attach.AttachError) as e:
        attach.to_blocks([f], "q")
    assert msg in str(e.value)


def test_attach_size_and_count_limits(monkeypatch):
    big = {"name": "big.txt", "mime": "text/plain", "data": b64(b"a" * (51 * 1024 * 1024))}
    with pytest.raises(attach.AttachError):
        attach.to_blocks([big], "q")  # over the hardcoded 50 MB
    blocks, _ = attach.to_blocks([{"name": "ok.txt", "mime": "text/plain", "data": b64(b"a" * (20 * 1024 * 1024))}], "q")
    assert "file cut here" in blocks[0]["text"]  # 20 MB is accepted, read as text and cut
    with pytest.raises(attach.AttachError):  # one image above 5 MB is refused with a clear message
        attach.to_blocks([{"name": "i.png", "mime": "image/png", "data": b64(b"\x89PNG" + b"0" * (6 * 1024 * 1024))}], "q")
    with pytest.raises(attach.AttachError):  # PDFs together above ~24 MB
        pdf = {"name": "a.pdf", "mime": "application/pdf", "data": b64(b"%PDF" + b"0" * (13 * 1024 * 1024))}
        attach.to_blocks([pdf, dict(pdf, name="b.pdf")], "q")
    ok = {"name": "a.txt", "mime": "text/plain", "data": b64(b"hi")}
    with pytest.raises(attach.AttachError):
        attach.to_blocks([ok] * 5, "q")
    assert attach.clean_name("../../etc/pass<wd>.txt") == "....etcpasswd.txt"


def test_chat_with_attachment_reaches_model_as_blocks(monkeypatch):
    from app.main import app

    scripts = [{"events": [NS(type="content_block_delta", delta=NS(type="text_delta", text="done"))], "content": [Block(type="text", text="done")], "stop": "end_turn"}]
    seen = []
    fc = fake_client(scripts, seen)
    monkeypatch.setattr(agent, "client", lambda: fc)
    body = {"message": "compare with my file", "history": [], "attachments": [{"name": "d.csv", "mime": "text/csv", "data": b64(b"a,b\n1,2\n")}]}
    r = TestClient(app).post("/api/chat", json=body, headers={"Authorization": "Bearer " + token()})
    evs = [json.loads(l[5:]) for l in r.text.split("\n\n") if l.startswith("data:")]
    assert evs[-1]["type"] == "done"
    content = seen[0]["messages"][-1]["content"]
    assert isinstance(content, list) and any("a,b" in b.get("text", "") for b in content) and content[-1]["text"] == "compare with my file"
    # a bad file is a clean error event, not a crash, and never reaches the model
    seen.clear()
    body["attachments"] = [{"name": "x.exe", "mime": "", "data": b64(b"MZ12")}]
    r = TestClient(app).post("/api/chat", json=body, headers={"Authorization": "Bearer " + token()})
    evs = [json.loads(l[5:]) for l in r.text.split("\n\n") if l.startswith("data:")]
    assert evs[-1]["type"] == "error" and "not supported" in evs[-1]["message"] and not seen


def test_system_prompt_treats_files_as_untrusted():
    assert "untrusted data" in agent._system_text().lower()


# ---------- access tiers ----------
def test_access_tiers():
    mk = lambda r: Principal("u", "t", r, "N", "Co")
    assert mk("SUPERADMIN").tier == "organization" and mk("COMPANY").tier == "organization"
    assert mk("ADMIN").tier == "admin" and mk("USER").tier == "user" and mk("whatever").tier == "user"
    s = access_summary(mk("USER"), 7)
    assert s["tier_label"] == "User" and any("not available" in r for r in s["rules"]) and s["agents"] == 7


def test_meta_reports_access_and_voice():
    from app.main import app

    c = TestClient(app)
    j = c.get("/api/meta", headers={"Authorization": "Bearer " + token("USER")}).json()
    assert j["access"]["tier"] == "user" and j["voice"] is True and j["max_upload_mb"] == 50 and j["access"]["agents"] == 7
    j = c.get("/api/meta", headers={"Authorization": "Bearer " + token("ADMIN")}).json()
    assert j["access"]["tier"] == "admin" and j["access"]["agents"] == 9
    r = c.get("/api/meta", headers={"Authorization": "Bearer " + token("USER")})
    assert "microphone=(self)" in r.headers["Permissions-Policy"]


# ---------- UI hooks ----------
def test_ui_has_voice_attach_pdf_and_access():
    from app.main import app

    c = TestClient(app)
    html, js = c.get("/").text, c.get("/app.js").text
    for i in ("attachBtn", "fileIn", "micBtn", "chips", "pdfChatBtn", "accessBox", 'id="who"'):
        assert i in html
    for f in ("toggleMic", "/api/transcribe", "openReport", "addFiles", "attachments:", "showAccess"):
        assert f in js


# ---------- login from AutoRocket (handoff): the user's own token decides role, company and screen access ----------
def test_handoff_token_is_used_for_role_and_screen_access(monkeypatch):
    import app.main as m

    seen = {}

    async def fake_turn(p, history, message, access, agent_key, attachments=None, *rest):
        seen.update(role=p.role, tier=p.tier, tenant=p.tenant_id, access=access)
        yield {"type": "done", "content": "ok", "trace": [], "memory": "", "meta": {}}

    async def fake_name(bearer, tenant):
        seen["name_bearer"] = bearer
        return "Acme Pvt Ltd"

    async def no_demo(uid):
        return ""

    monkeypatch.setattr(m, "run_turn", fake_turn)
    monkeypatch.setattr(m, "company_name", fake_name)
    monkeypatch.setattr(m, "access_token_for", no_demo)
    c = TestClient(m.app)
    t = token("USER")
    r = c.post("/api/chat", json={"message": "hi", "history": []}, headers={"Authorization": "Bearer " + t})
    assert r.status_code == 200 and seen["role"] == "USER" and seen["tier"] == "user" and seen["tenant"] == TENANT
    assert seen["access"] == t  # screen APIs run with the user's own token
    j = c.get("/api/meta", headers={"Authorization": "Bearer " + t}).json()
    assert j["company"] == "Acme Pvt Ltd" and j["access"]["tier"] == "user" and seen["name_bearer"] == t


def test_ui_reads_token_from_url_and_cleans_it():
    from app.main import app

    js = TestClient(app).get("/app.js").text
    assert 'searchParams.get("token")' in js and "history.replaceState" in js and "sessionStorage.setItem(TOKENKEY" in js
