"""Company-wise AI key (Claude or OpenAI), the OpenAI adapter and the key lookup. No network, no database."""
import asyncio
import json
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

import app.agent as agent
from app import db, llm_openai, tenantkey
from app.config import get_settings

from test_api import Block, SECRET, TENANT, fake_client, token  # noqa: F401


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("DEMO_ACCESS_KEY", "k")
    get_settings.cache_clear()
    tenantkey.invalidate()
    yield
    get_settings.cache_clear()
    tenantkey.invalidate()


# ---------- key parsing and lookup ----------
def test_parse_provider_and_rejects_bad_keys():
    assert tenantkey._parse("sk-ant-api03-" + "a" * 30).provider == "anthropic"
    assert tenantkey._parse("sk-proj-" + "b" * 30).provider == "openai"
    assert tenantkey._parse("  sk-proj-" + "b" * 30 + "\n").key.startswith("sk-proj-")
    for bad in (None, "", "short", "sk-proj-has space inside" + "x" * 20):
        assert tenantkey._parse(bad) is None
    assert "sk-ant" not in repr(tenantkey._parse("sk-ant-api03-" + "a" * 30))


def test_resolve_caches_and_never_queries_twice(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://x")
    get_settings.cache_clear()
    calls = []

    async def fake(sql, params, timeout_ms=5000):
        calls.append((sql, params))
        return ("sk-ant-api03-" + "z" * 30,)

    monkeypatch.setattr(tenantkey, "fetch_one_read_only", fake)
    a = asyncio.run(tenantkey.resolve(TENANT))
    b = asyncio.run(tenantkey.resolve(TENANT))
    assert a.provider == "anthropic" and a is b and len(calls) == 1
    assert calls[0][1] == (TENANT,) and "%s" in calls[0][0] and TENANT not in calls[0][0]  # parameterised, never string-built


def test_resolve_safe_failures(monkeypatch):
    assert asyncio.run(tenantkey.resolve(TENANT)) is None  # no DATABASE_URL
    monkeypatch.setenv("DATABASE_URL", "postgresql://x")
    get_settings.cache_clear()

    async def boom(*a, **k):
        raise RuntimeError("secret-password-in-message")

    monkeypatch.setattr(tenantkey, "fetch_one_read_only", boom)
    with pytest.raises(tenantkey.TenantKeyUnavailable):  # a database problem is NOT "no key" (never fall back silently to another key)
        asyncio.run(tenantkey.resolve(TENANT))
    assert asyncio.run(tenantkey.resolve("bad id; drop")) is None


def test_fetch_one_read_only_is_parameterised(monkeypatch):
    seen = []

    class Cur:
        async def execute(self, sql, params=None):
            seen.append((sql, params))

        async def fetchone(self):
            return ("k",)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    class Conn:
        def cursor(self):
            return Cur()

        async def rollback(self):
            seen.append("rollback")

    class Pool:
        def connection(self):
            class C:
                async def __aenter__(s):
                    return Conn()

                async def __aexit__(s, *a):
                    return False

            return C()

    async def gp():
        return Pool()

    monkeypatch.setattr(db, "get_pool", gp)
    assert asyncio.run(db.fetch_one_read_only('SELECT 1 WHERE "id" = %s', ("t1",))) == ("k",)
    assert ('SELECT 1 WHERE "id" = %s', ("t1",)) in seen and seen[-1] == "rollback"


# ---------- OpenAI adapter ----------
def test_message_conversion():
    system = [{"type": "text", "text": "SYS", "cache_control": {"type": "ephemeral"}}, {"type": "text", "text": "DYN"}]
    msgs = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": [{"type": "text", "text": "ok"}, {"type": "tool_use", "id": "t1", "name": "run_sql", "input": {"sql": "SELECT 1"}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "rows=1", "cache_control": {"type": "ephemeral"}}]},
        {"role": "user", "content": [{"type": "text", "text": "see"}, {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAA"}},
                                      {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": "BBB"}}]},
    ]
    out = llm_openai.to_openai_messages(system, msgs)
    assert out[0] == {"role": "system", "content": "SYS\n\nDYN"}
    asst = out[2]
    assert asst["content"] == "ok" and asst["tool_calls"][0]["function"] == {"name": "run_sql", "arguments": json.dumps({"sql": "SELECT 1"})}
    assert out[3] == {"role": "tool", "tool_call_id": "t1", "content": "rows=1"}
    parts = out[4]["content"]
    assert parts[1]["image_url"]["url"] == "data:image/png;base64,AAA" and parts[2]["file"]["file_data"] == "data:application/pdf;base64,BBB"
    assert "cache_control" not in json.dumps(out)
    t = llm_openai.to_openai_tools([{"name": "x", "description": "d", "input_schema": {"type": "object", "properties": {}}}])
    assert t[0]["function"]["name"] == "x" and t[0]["type"] == "function"


def _chunk(content=None, tool_calls=None, finish=None, usage=None, refusal=None):
    ch = NS(delta=NS(content=content, tool_calls=tool_calls, refusal=refusal), finish_reason=finish)
    return NS(choices=[ch] if (content is not None or tool_calls or finish or refusal) else [], usage=usage)


def _tc(i, id=None, name=None, args=None):
    return NS(index=i, id=id, function=NS(name=name, arguments=args))


class FakeOpenAI:
    def __init__(self, chunks, seen):
        self.chat = NS(completions=NS(create=self._create))
        self._chunks, self._seen = chunks, seen

    async def _create(self, **kw):
        self._seen.append(kw)

        async def gen():
            for c in self._chunks:
                yield c

        return gen()


def _run_stream(chunks, **kw):
    seen = []
    ad = llm_openai.OpenAIAdapter(FakeOpenAI(chunks, seen))

    async def go():
        evs = []
        async with ad.messages.stream(model="gpt-4o", max_tokens=100, system=[{"type": "text", "text": "s"}], messages=[{"role": "user", "content": "q"}], **kw) as st:
            async for e in st:
                evs.append(e)
            fin = await st.get_final_message()
        return evs, fin

    evs, fin = asyncio.run(go())
    return evs, fin, seen


def test_stream_text_and_usage():
    usage = NS(prompt_tokens=100, completion_tokens=7, prompt_tokens_details=NS(cached_tokens=60))
    evs, fin, seen = _run_stream([_chunk("Hel"), _chunk("lo"), _chunk(finish="stop"), _chunk(usage=usage)])
    assert "".join(e.delta.text for e in evs) == "Hello" and fin.stop_reason == "end_turn"
    assert fin.usage.input_tokens == 40 and fin.usage.cache_read_input_tokens == 60 and fin.usage.output_tokens == 7
    assert fin.content[0].model_dump()["text"] == "Hello"
    assert seen[0]["stream"] is True and seen[0]["max_completion_tokens"] == 100 and "tools" not in seen[0]


def test_stream_parallel_tool_calls_in_fragments():
    chunks = [_chunk(tool_calls=[_tc(0, "c1", "run_sql", '{"sql":')]), _chunk(tool_calls=[_tc(1, "c2", "app_api", "")]),
              _chunk(tool_calls=[_tc(0, None, None, ' "SELECT 1"}')]), _chunk(tool_calls=[_tc(1, None, None, '{"endpoint": "x"}')]), _chunk(finish="tool_calls")]
    evs, fin, seen = _run_stream(chunks, tools=[{"name": "run_sql", "description": "", "input_schema": {"type": "object"}}], tool_choice={"type": "none"})
    starts = [(e.content_block.id, e.content_block.name) for e in evs if e.type == "content_block_start"]
    assert starts == [("c1", "run_sql"), ("c2", "app_api")] and fin.stop_reason == "tool_use"
    assert [b.model_dump() for b in fin.content] == [
        {"type": "tool_use", "id": "c1", "name": "run_sql", "input": {"sql": "SELECT 1"}},
        {"type": "tool_use", "id": "c2", "name": "app_api", "input": {"endpoint": "x"}}]
    assert seen[0]["tool_choice"] == "none" and seen[0]["tools"][0]["type"] == "function"


def test_stream_refusal_and_bad_json():
    _, fin, _ = _run_stream([_chunk(refusal="no"), _chunk(finish="stop")])
    assert fin.stop_reason == "refusal"
    _, fin, _ = _run_stream([_chunk(tool_calls=[_tc(0, "c1", "run_sql", "{broken")]), _chunk(finish="tool_calls")])
    assert fin.content[0].input == {} and fin.stop_reason == "tool_use"


# ---------- through /api/chat ----------
def _chat(client, role="SUPERADMIN"):
    r = client.post("/api/chat", json={"message": "hello", "history": []}, headers={"Authorization": "Bearer " + token(role)})
    return r


def test_company_openai_key_is_used_and_model_is_openai(monkeypatch):
    from app.main import app

    seen = []
    chunks = [_chunk("Hi there"), _chunk(finish="stop"), _chunk(usage=NS(prompt_tokens=10, completion_tokens=2, prompt_tokens_details=None))]

    async def fake_resolve(tid):
        return tenantkey.TenantKey("openai", "sk-proj-" + "q" * 30)

    monkeypatch.setattr(tenantkey, "resolve", fake_resolve)
    monkeypatch.setattr("app.llm_openai.make_openai_client", lambda key: llm_openai.OpenAIAdapter(FakeOpenAI(chunks, seen)))
    agent._tenant_clients.clear()
    r = _chat(TestClient(app))
    evs = [json.loads(l[5:]) for l in r.text.split("\n\n") if l.startswith("data:")]
    assert evs[-1]["type"] == "done" and evs[-1]["content"] == "Hi there" and evs[-1]["meta"]["model"] == "gpt-4o"
    assert seen and seen[0]["model"] == "gpt-4o" and "sk-proj" not in r.text


def test_company_claude_key_uses_anthropic_client(monkeypatch):
    from app.main import app

    async def fake_resolve(tid):
        return tenantkey.TenantKey("anthropic", "sk-ant-api03-" + "q" * 30)

    scripts = [{"events": [NS(type="content_block_delta", delta=NS(type="text_delta", text="ok"))], "content": [Block(type="text", text="ok")], "stop": "end_turn"}]
    seen = []
    fc = fake_client(scripts, seen)
    monkeypatch.setattr(tenantkey, "resolve", fake_resolve)
    monkeypatch.setattr(agent, "client_for", lambda tk: fc)
    evs = [json.loads(l[5:]) for l in _chat(TestClient(app)).text.split("\n\n") if l.startswith("data:")]
    assert evs[-1]["type"] == "done" and seen[0]["model"] == get_settings().model


def test_no_company_key_and_no_server_key_is_a_clear_message(monkeypatch):
    from app.main import app

    async def none(tid):
        return None

    monkeypatch.setattr(tenantkey, "resolve", none)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    get_settings.cache_clear()
    r = _chat(TestClient(app))
    assert r.status_code == 409 and "Company Profile" in r.json()["detail"]


def test_error_messages_for_own_key():
    class AuthenticationError(Exception):
        pass

    assert "Company Profile" in agent._friendly_llm_error(AuthenticationError("401"), True)
    assert "not configured" in agent._friendly_llm_error(AuthenticationError("401"), False)
    assert "no credit" in agent._friendly_llm_error(Exception("insufficient_quota: ..."), True)
