"""Wiring test with a FAKE Claude and FAKE database: auth, SSE stream, tool loop, guard integration, memory digest."""
import json
import time
from types import SimpleNamespace as NS

import jwt
import pytest
from fastapi.testclient import TestClient

import app.agent as agent
from app.config import get_settings

SECRET = "test-secret"
TENANT = "tenant12345678"


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("DEMO_ACCESS_KEY", "k")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def token(role="SUPERADMIN", **claims):
    """Like AutoRocket's boardroom token: carries a `tally` claim (the AI Accountant needs a Tally page). Extra claims can override."""
    body = {"userId": "u1", "tenantId": TENANT, "role": role, "name": "T", "tally": {"pages": ["overview"], "companyIds": None}, "exp": int(time.time()) + 600}
    body.update(claims)
    return jwt.encode({k: v for k, v in body.items() if v is not Ellipsis}, SECRET, algorithm="HS256")


class Block:
    def __init__(self, **kw):
        self.__dict__.update(kw)

    def model_dump(self, **_):
        return {k: v for k, v in self.__dict__.items()}


class FakeStream:
    def __init__(self, script):
        self.script = script

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def __aiter__(self):
        for e in self.script["events"]:
            yield e

    async def get_final_message(self):
        return NS(content=self.script["content"], stop_reason=self.script["stop"], usage=NS(input_tokens=10, output_tokens=5, cache_read_input_tokens=0, cache_creation_input_tokens=0))


def fake_client(scripts, seen):
    it = iter(scripts)

    class M:
        def stream(self, **kw):
            seen.append(kw)
            return FakeStream(next(it))

    return NS(messages=M())


def run(client, body, role="SUPERADMIN"):
    r = client.post("/api/chat", json=body, headers={"Authorization": "Bearer " + token(role)})
    assert r.status_code == 200, r.text
    return [json.loads(l[5:]) for l in r.text.split("\n\n") if l.startswith("data:")]


def test_requires_auth_and_health():
    from app.main import app

    c = TestClient(app)
    assert c.get("/health").json() == {"ok": True}
    assert c.post("/api/chat", json={"message": "hi"}).status_code == 401
    assert c.post("/api/chat", json={"message": "hi"}, headers={"Authorization": "Bearer bad"}).status_code == 401
    assert c.get("/").status_code == 200  # static UI


def test_tool_loop_runs_guarded_sql_and_streams(monkeypatch):
    from app.main import app

    ran = {}

    async def fake_db(sql, max_rows, timeout):
        ran["sql"] = sql
        return {"columns": ["n"], "rows": [[7]], "row_count": 1, "truncated": False}

    monkeypatch.setattr(agent, "run_read_only", fake_db)
    sql = 'SELECT count(*) AS n FROM "Vendor"'
    scripts = [
        {"events": [NS(type="content_block_start", content_block=NS(type="tool_use", id="t1", name="run_sql"))],
         "content": [Block(type="tool_use", id="t1", name="run_sql", input={"sql": sql, "purpose": "Count vendors"})], "stop": "tool_use"},
        {"events": [NS(type="content_block_delta", delta=NS(type="text_delta", text="You have **7** vendors."))],
         "content": [Block(type="text", text="You have **7** vendors.")], "stop": "end_turn"},
    ]
    seen = []
    fc = fake_client(scripts, seen)
    monkeypatch.setattr(agent, "client", lambda: fc)
    evs = run(TestClient(app), {"message": "how many vendors?", "history": []})
    types = [e["type"] for e in evs]
    assert types == ["tool_start", "consulting", "tool_end", "text", "done"]  # the Super Agent says which department it asks (Purchase owns "Vendor")
    done = evs[-1]
    assert done["content"] == "You have **7** vendors."
    assert f"'{TENANT}'" in ran["sql"] and "LIMIT 500" in ran["sql"]  # tenant filter + cap were added by the guard
    assert done["trace"][0]["sql"] == sql  # admin sees the SQL the model wrote
    assert "rows=1" in done["memory"] and sql[:20] in done["memory"]
    assert seen[0]["system"][0]["cache_control"] == {"type": "ephemeral"}


def test_user_role_never_gets_sql_text_and_blocked_table_is_refused(monkeypatch):
    from app.main import app

    async def fake_db(*a):  # must not be reached for a blocked table
        raise AssertionError("db reached")

    monkeypatch.setattr(agent, "run_read_only", fake_db)
    scripts = [
        {"events": [], "content": [Block(type="tool_use", id="t1", name="run_sql", input={"sql": 'SELECT * FROM "RefreshToken"', "purpose": "x"})], "stop": "tool_use"},
        {"events": [NS(type="content_block_delta", delta=NS(type="text_delta", text="I can't read that."))], "content": [Block(type="text", text="I can't read that.")], "stop": "end_turn"},
    ]
    seen = []
    fc = fake_client(scripts, seen)
    monkeypatch.setattr(agent, "client", lambda: fc)
    evs = run(TestClient(app), {"message": "show tokens", "history": []}, role="USER")
    assert evs[-1]["type"] == "done" and evs[-1]["trace"][0]["ok"] is False
    assert "sql" not in evs[-1]["trace"][0]
    tr = seen[1]["messages"][-1]["content"][0]
    assert tr["is_error"] is True and "not" in tr["content"].lower()


def test_history_and_memory_reach_the_model(monkeypatch):
    from app.main import app

    scripts = [{"events": [NS(type="content_block_delta", delta=NS(type="text_delta", text="ok"))], "content": [Block(type="text", text="ok")], "stop": "end_turn"}]
    seen = []
    fc = fake_client(scripts, seen)
    monkeypatch.setattr(agent, "client", lambda: fc)
    run(TestClient(app), {"message": "and overdue?", "history": [{"role": "user", "content": "pending POs?"}, {"role": "assistant", "content": "1 pending", "memory": "- SQL: SELECT ..."}]})
    msgs = seen[0]["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]
    assert "SELECT ..." in msgs[1]["content"] and msgs[2]["content"] == "and overdue?"


def test_session_needs_key(monkeypatch):
    from app.main import app

    monkeypatch.setenv("DEMO_MOBILE", "1")
    monkeypatch.setenv("DEMO_PASSWORD", "p")
    get_settings.cache_clear()
    c = TestClient(app)
    assert c.get("/api/session").status_code == 401


def test_session_open_when_no_key_configured(monkeypatch):
    from app.main import app
    import app.main as m

    monkeypatch.setenv("DEMO_MOBILE", "1")
    monkeypatch.setenv("DEMO_PASSWORD", "p")
    monkeypatch.delenv("DEMO_ACCESS_KEY")
    get_settings.cache_clear()

    async def fake():
        return NS(token="tok", company="Acme", exp=0)

    monkeypatch.setattr(m, "demo_session", fake)
    r = TestClient(app).get("/api/session")
    assert r.status_code == 200 and r.json() == {"token": "tok", "company": "Acme"}


def test_agents_list_and_role_access():
    from app.main import app

    c = TestClient(app)
    h = lambda role: {"Authorization": "Bearer " + token(role)}
    admin = [a["key"] for a in c.get("/api/agents", headers=h("ADMIN")).json()["agents"]]
    user = [a["key"] for a in c.get("/api/agents", headers=h("USER")).json()["agents"]]
    assert len(admin) == 9 and "cfo" in admin and "accountant" in admin
    assert "cfo" not in user and "accountant" not in user and "super" in user
    r = c.post("/api/chat", json={"message": "hi", "agent": "cfo"}, headers=h("USER"))
    assert r.status_code == 403
    assert c.get("/").text.count("agentGrid") == 1  # home screen exists
