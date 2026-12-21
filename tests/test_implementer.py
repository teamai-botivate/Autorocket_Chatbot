"""Implementer agent: knowledge-only (no data tools), routed knowledge files, access rules."""
import re
from types import SimpleNamespace as NS

from fastapi.testclient import TestClient

import app.agent as agent
from app import agents as A
from app import guide
from app.policy import Principal
from test_api import Block, env, fake_client, run, token  # noqa: F401 (env = autouse fixture)


def test_listed_for_user_and_admin_and_narrowed_by_claim():
    for role in ("USER", "ADMIN"):
        assert "implementer" in [a.key for a in A.allowed_for(Principal("u", "tenant12345678", role))]
    p = Principal("u", "tenant12345678", "USER", agents=frozenset({"coo"}))
    assert "implementer" not in [a.key for a in A.allowed_for(p)]
    ag = A.get_agent("implementer")
    assert ag.knowledge and not ag.use_tools and A.ORDER.index("implementer") < A.ORDER.index("accountant")


def test_routing_picks_the_right_files():
    assert "wf_purchase" in guide.route_topics("Purchase indent se PO kaise banta hai?")
    assert "wf_hr" in guide.route_topics("leave request approve kaise hota hai")
    assert guide.route_topics("xyzzy") == list(guide.FALLBACK)
    assert len(guide.route_topics("purchase hr store petty cash tally machine lead")) <= guide.MAX_FILES
    assert "wf_petty_cash_mom_docs" in guide.route_topics("and who approves it?", "petty cash entry kaise karte hain")


def test_knowledge_files_exist_without_flow_charts():
    names = guide.available()
    assert set(guide.TOPICS) <= set(names) and len(names) == 15
    for n in names:
        txt = (guide.KB_DIR / f"{n}.md").read_text(encoding="utf-8")
        assert "```" not in txt and not re.search(r"(?i)^## Flow chart", txt, re.M)


def test_no_tools_sent_and_knowledge_in_uncached_block(monkeypatch):
    from app.main import app

    scripts = [{"events": [NS(type="content_block_delta", delta=NS(type="text_delta", text="1. Open Purchase."))],
                "content": [Block(type="text", text="1. Open Purchase.")], "stop": "end_turn"}]
    seen = []
    monkeypatch.setattr(agent, "client", lambda: fake_client(scripts, seen))
    evs = run(TestClient(app), {"message": "Purchase indent se PO kaise banta hai?", "history": [], "agent": "implementer"}, role="USER")
    assert evs[-1]["type"] == "done"
    kw = seen[0]
    assert "tools" not in kw and "tool_choice" not in kw
    static, dynamic = kw["system"][0], kw["system"][1]
    assert static.get("cache_control") and "KNOWLEDGE FILE" not in static["text"]
    assert "KNOWLEDGE BASE" in dynamic["text"] and "KNOWLEDGE FILE: wf_purchase" in dynamic["text"]
    assert "run_sql" not in static["text"] and "Tables you can use" not in static["text"]


def test_workspace_page_served():
    from app.main import app

    assert TestClient(app).get("/workspace/implementer").status_code == 200
