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


def test_agent_names_stay_visible_unless_the_window_is_tiny():
    """In a short OS popup (or a zoomed browser) the agents used to turn into names-less icons at max-height 660px."""
    import re

    css = TestClient(__import__("app.main", fromlist=["app"]).app).get("/style.css").text
    for m in re.finditer(r"@media\(max-height:(\d+)px\)\{(.*?)\}\}?", css):
        if ".arow .txt{display:none}" in m.group(0):
            assert int(m.group(1)) <= 520, m.group(1)


def test_chat_delete_does_not_use_a_native_dialog():
    """confirm() is blocked inside the OS iframe (sandbox without allow-modals): the old delete button silently did nothing."""
    js = _js()
    assert "confirm(" not in js and "alert(" not in js and "prompt(" not in js
    body = js[js.index("function renderConvs()"): js.index("function newChat()")]
    assert "askDelete(c, ag)" in body and "function askDelete" in js  # the in-page confirmation card
    card = js[js.index("function askDelete"): js.index("function newChat()")]
    assert 'role", "dialog"' in card and "Delete this chat?" in card and '"Escape"' in card and "Cancel" in card  # accessible card: Esc, Cancel, Delete
