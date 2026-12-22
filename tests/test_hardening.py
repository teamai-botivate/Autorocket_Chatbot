"""Fixes from the independent security review: body guard, unknown agent, organisation view only for admin roles, key lookup failure, token masking."""
import asyncio
import json
import logging
import time
from types import SimpleNamespace as NS

import jwt
import pytest
from fastapi.testclient import TestClient

from app import llm_openai, tenantkey
from app.config import get_settings
from app.guard import TENANT_RE

from test_api import SECRET, TENANT, token  # noqa: F401


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    get_settings.cache_clear()
    tenantkey.invalidate()
    yield
    get_settings.cache_clear()


def _client():
    from app.main import app

    return TestClient(app)


def test_big_unauthenticated_body_is_rejected_before_it_is_read():
    c = _client()
    r = c.post("/api/transcribe", content=b"x" * (14 * 1024 * 1024))
    assert r.status_code == 401  # no token: refused first, whatever the size
    r = c.post("/api/chat", content=b'{"message":"x","attachments":[{"name":"a","data":"' + b"A" * (76 * 1024 * 1024) + b'"}]}', headers={"Content-Type": "application/json"})
    assert r.status_code == 401


def test_oversize_body_with_a_valid_token_is_413():
    c = _client()
    h = {"Authorization": "Bearer " + token("USER")}
    assert c.post("/api/transcribe", content=b"x" * (14 * 1024 * 1024), headers=h).status_code == 413
    assert c.post("/api/chat", content=b"x" * (76 * 1024 * 1024), headers={**h, "Content-Type": "application/json"}).status_code == 413


def test_unknown_agent_never_falls_back_to_super():
    c = _client()
    t = jwt.encode({"userId": "u1", "tenantId": TENANT, "role": "ADMIN", "name": "T", "agents": ["hr"], "exp": int(time.time()) + 600}, SECRET, algorithm="HS256")
    r = c.post("/api/chat", json={"message": "hi", "history": [], "agent": "nope"}, headers={"Authorization": "Bearer " + t})
    assert r.status_code == 404
    r = c.post("/api/chat", json={"message": "hi", "history": [], "agent": "super"}, headers={"Authorization": "Bearer " + t})
    assert r.status_code == 403  # super is not in the token's list


def test_organisation_view_needs_an_admin_role():
    from app.auth import verify_token

    comps = [{"id": TENANT, "name": "A Co"}, {"id": "tenant99999999", "name": "B Co"}]

    def tok(role):
        return jwt.encode({"userId": "u1", "tenantId": TENANT, "role": role, "name": "T", "companies": comps, "exp": int(time.time()) + 600}, SECRET, algorithm="HS256")

    assert verify_token(tok("ADMIN")).multi_company is True and verify_token(tok("SUPERADMIN")).multi_company is True
    assert verify_token(tok("USER")).multi_company is False and verify_token(tok("USER")).companies == ()


def test_key_lookup_failure_is_a_503_not_a_silent_fallback(monkeypatch):
    async def boom(tid):
        raise tenantkey.TenantKeyUnavailable()

    monkeypatch.setattr(tenantkey, "resolve", boom)
    r = _client().post("/api/chat", json={"message": "hi", "history": []}, headers={"Authorization": "Bearer " + token()})
    assert r.status_code == 503 and "AI settings" in r.json()["detail"]


def test_access_log_masks_the_handoff_token():
    from app.main import _MaskToken

    rec = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', ("1.2.3.4:5", "GET", "/workspace/hr?token=eyJhbGciOi.abc.def&x=1", "1.1", 200), None)
    _MaskToken().filter(rec)
    assert "eyJ" not in rec.getMessage() and "token=***&x=1" in rec.getMessage()


def test_tenant_regex_rejects_trailing_newline():
    assert TENANT_RE.match("abcdef12") and not TENANT_RE.match("abcdef12\n")


def test_openai_tool_call_cut_off_by_max_tokens_is_not_run():
    def tc(i, id=None, name=None, args=None):
        return NS(index=i, id=id, function=NS(name=name, arguments=args))

    chunks = [NS(choices=[NS(delta=NS(content=None, tool_calls=[tc(0, "c1", "run_sql", '{"sql": "SELE')], refusal=None), finish_reason="length")], usage=None)]

    class C:
        chat = NS(completions=NS(create=None))

    async def create(**kw):
        async def g():
            for ch in chunks:
                yield ch
        return g()

    C.chat.completions.create = create
    ad = llm_openai.OpenAIAdapter(C())

    async def go():
        async with ad.messages.stream(model="m", max_tokens=5, system=[], messages=[{"role": "user", "content": "q"}], tools=[{"name": "run_sql", "description": "", "input_schema": {"type": "object"}}]) as st:
            async for _ in st:
                pass
            return await st.get_final_message()

    fin = asyncio.run(go())
    assert fin.stop_reason == "max_tokens" and not any(getattr(b, "type", "") == "tool_use" for b in fin.content)


def test_client_cache_key_is_a_digest():
    import app.agent as agent

    agent._tenant_clients.clear()
    tk = tenantkey.TenantKey("openai", "sk-proj-" + "z" * 30)
    import app.llm_openai as lo

    orig = lo.make_openai_client
    lo.make_openai_client = lambda key: NS(k=key)
    try:
        agent.client_for(tk)
    finally:
        lo.make_openai_client = orig
    assert all("zzzz" not in str(k) for k in agent._tenant_clients)
