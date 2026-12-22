"""The Super Agent tells the user which department agents it is asking (stage line) and lists them under the answer."""
import json
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

import app.agent as agent
from app import agents as agents_mod
from app.config import get_settings

from test_api import Block, SECRET, fake_client, token  # noqa: F401


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_owner_lookup_for_screens_and_tables():
    hr_ep = next(iter(agents_mod.get_agent("hr").endpoints))
    owners = agents_mod.consulted_agents("app_api", {"endpoint": "hr_attendance_daily"})
    assert [a.key for a in owners] == ["hr"]  # one screen, one agent (prefix match), no Strategy next to it
    assert [a.key for a in agents_mod.consulted_agents("app_api", {"endpoint": "hr_advance_request_stats"})] == ["hr"]  # shared with CFO, but the name says HR
    sales_lead = next(e for e in sorted(agents_mod.get_agent("sales").endpoints) if "lead" in e)
    assert [a.key for a in agents_mod.consulted_agents("app_api", {"endpoint": sales_lead})] == ["sales"]
    two = agents_mod.consulted_agents("run_sql", {"sql": 'SELECT 1 FROM "HrEmployee" e JOIN "L2OLead" l ON true'})
    assert {a.key for a in two} == {"hr", "sales"}
    t = agents_mod.consulted_agents("run_sql", {"sql": 'SELECT count(*) FROM "HrEmployee" e JOIN "HrAttendance" a ON a."employeeId"=e."employeeId"'})
    assert t and t[0].key == "hr"
    assert agents_mod.consulted_agents("search_schema", {"query": "x"}) == []
    assert agents_mod.consulted_agents("app_api", {"endpoint": "no_such_endpoint"}) == []


def _run(client, agent_key, monkeypatch, tool_input):
    scripts = [
        {"events": [NS(type="content_block_start", content_block=NS(type="tool_use", id="t1", name="app_api"))],
         "content": [Block(type="tool_use", id="t1", name="app_api", input=tool_input)], "stop": "tool_use"},
        {"events": [NS(type="content_block_delta", delta=NS(type="text_delta", text="ok"))], "content": [Block(type="text", text="ok")], "stop": "end_turn"},
    ]
    fc = fake_client(scripts, [])

    async def fake_call(*a, **k):
        return "{}", "/x"

    monkeypatch.setattr(agent, "client", lambda: fc)
    monkeypatch.setattr(agent.appapi, "call", fake_call)
    r = client.post("/api/chat", json={"message": "hi", "history": [], "agent": agent_key}, headers={"Authorization": "Bearer " + token()})
    return [json.loads(l[5:]) for l in r.text.split("\n\n") if l.startswith("data:")]


def test_super_agent_emits_consulting_and_lists_consulted_agents(monkeypatch):
    from app.main import app

    hr_ep = sorted(agents_mod.get_agent("hr").endpoints)[0]
    evs = _run(TestClient(app), "super", monkeypatch, {"endpoint": hr_ep, "purpose": "Reading today's attendance"})
    types = [e["type"] for e in evs]
    assert types.index("tool_start") < types.index("consulting") < types.index("tool_end")
    c = next(e for e in evs if e["type"] == "consulting")
    assert c["id"] == "t1" and "hr" in [a["key"] for a in c["agents"]] and c["purpose"] == "Reading today's attendance"
    assert "hr" in [a["key"] for a in evs[-1]["meta"]["consulted"]]


def test_department_agents_do_not_emit_consulting(monkeypatch):
    from app.main import app

    hr_ep = sorted(agents_mod.get_agent("hr").endpoints)[0]
    evs = _run(TestClient(app), "hr", monkeypatch, {"endpoint": hr_ep})
    assert "consulting" not in [e["type"] for e in evs] and evs[-1]["meta"]["consulted"] == []


def test_ui_shows_who_the_super_agent_asks():
    from app.main import app

    c = TestClient(app)
    js, css = c.get("/app.js").text, c.get("/style.css").text
    assert 'ev.type === "consulting"' in js and '"Asking "' in js  # typing stage line
    assert 'el("span", "cl-t", "Consulted:")' in js and "m.meta.consulted" in js  # chips under the answer
    assert ".consulted .cc" in css
