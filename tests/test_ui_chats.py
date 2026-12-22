"""The chat list shows the chats of EVERY agent, each tagged with its agent, on the home screen and in every workspace."""
from fastapi.testclient import TestClient


def _js():
    from app.main import app

    return TestClient(app).get("/app.js").text


def test_chat_list_is_not_filtered_by_agent_and_shows_the_agent():
    js = _js()
    start = js.index("function renderConvs()")
    body = js[start: js.index("function newChat()")]
    assert "agentKey" not in body.split("convs.filter(")[1].split(".forEach")[0]  # no per-agent filter any more
    assert '"cl"' in body and "ag.name" in body and '"cagent"' in body and "relTime(c.ts)" in body  # agent icon + agent name (+ time) on every row
    assert "agentOf(c.agent" in body and "includes(q)" in body  # search also matches the agent name
    assert "pendingConv = c.id" in body  # opening a chat of another agent switches to that agent


def test_chats_box_is_visible_on_the_home_screen_too():
    js = _js()
    home = js[js.index("agentKey = null; current = null;"): js.index("agentKey = a.key;")]
    assert '$("chatsBox").hidden = false' in home and '$("newBtn").hidden = true' in home
    assert '$("newBtn").hidden = false' in js[js.index("agentKey = a.key;"):]
    css = TestClient(__import__("app.main", fromlist=["app"]).app).get("/style.css").text
    assert ".conv .cagent" in css and ".conv .ctext .cl" in css
