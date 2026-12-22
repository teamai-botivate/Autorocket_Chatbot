"""Answer actions are icon-only with a tooltip; the 'Basis:' line moves into 'Why this answer?' instead of sitting under the answer."""
import json
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent


def _js():
    from app.main import app

    return TestClient(app).get("/app.js").text


def _take_basis(text: str) -> dict:
    js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    code = js[js.index("function takeBasis"): js.index("async function copyAnswer")]
    out = subprocess.run(["node", "-e", code + "\nprocess.stdout.write(JSON.stringify(takeBasis(" + json.dumps(text) + ")));"], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def test_basis_is_taken_out_of_the_answer_text():
    r = _take_basis("You have **25 active employees**.\n\nBasis: the Employee page stat cards, status = active.")
    assert r == {"text": "You have **25 active employees**.", "basis": "the Employee page stat cards, status = active."}
    r = _take_basis("Total is 5.\n\n**Basis:** employee records as of today. Deleted ones are excluded.")
    assert r["text"] == "Total is 5." and r["basis"].startswith("employee records as of today")
    r = _take_basis("Answer only.")
    assert r == {"text": "Answer only.", "basis": ""}
    r = _take_basis("Basis: only a basis")  # a partial / basis-only message while streaming
    assert r["text"] == "" and r["basis"] == "only a basis"
    r = _take_basis("Today has 1 record.\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\nBasis: rows dated today with a selfie.\n\nDo you want a different date?")  # a closing question after Basis
    assert r["basis"] == "rows dated today with a selfie." and r["text"].endswith("Do you want a different date?") and "Basis" not in r["text"]
    r = _take_basis("The basis of the plan is simple.\n\nSecond paragraph.")  # the word inside normal text is not a Basis line
    assert r["basis"] == "" and "Second paragraph." in r["text"]


def test_basis_shows_in_why_and_not_under_the_answer():
    js = _js()
    assert 'row("Basis", basis)' in js  # inside whyPanel
    assert js.count("takeBasis(sp.text).text") >= 2  # answer bubble + live streaming paint
    assert "takeBasis(" in js[js.index("function whyPanel"): js.index("function whyPanel") + 900]


def test_actions_are_icon_only_with_a_tooltip():
    from app.main import app

    c = TestClient(app)
    js, css = c.get("/app.js").text, c.get("/style.css").text
    fn = js[js.index("function actBtn"): js.index("function actBtn") + 330]
    assert "dataset.tip = label" in fn and "<span>" not in fn and 'setAttribute("aria-label", label)' in fn
    assert ".act::after{content:attr(data-tip)" in css and ".act span{display:none}" in css


def test_first_question_from_the_os_page_is_taken_once_and_removed_from_the_url():
    js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    code = js[js.index("function takeQuestion"): js.index("function dropQuestion")]
    run = lambda q: subprocess.run(["node", "-e", code + "\nprocess.stdout.write(JSON.stringify(takeQuestion(" + json.dumps(q) + ")));"], capture_output=True, text=True, check=True).stdout  # noqa: E731
    assert json.loads(run("?token=abc&q=How%20many%20active+employees%3F")) == "How many active employees?"
    assert json.loads(run("?q=" + "a" * 5000)) == "a" * 4000
    assert json.loads(run("?token=abc")) == "" and json.loads(run("?q=%E0%A4%A")) == ""  # none / malformed encoding
    assert "<" in json.loads(run("?q=%3Cb%3Ex")) and True  # it stays plain text: it is put in the textarea and sent as a normal question
    boot = js[js.index("async function boot()"): js.index("async function boot()") + 3000]
    assert "dropQuestion()" in boot and "pendingQ && agentKey && !busy" in boot and 'pendingQ = ""' in boot  # sent once, only after sign-in and agent selection


def test_not_signed_in_shows_one_clear_screen():
    from app.main import app

    c = TestClient(app)
    html, js = c.get("/").text, c.get("/app.js").text
    assert 'id="signin"' in html and "Please sign in from AutoRocket" in html and 'href="https://autorocket.in/ai-boardroom"' in html
    assert "function showSignin" in js and "if (!token) showSignin(e.message)" in js and 'signin").hidden = true' in js  # shown on a failed sign-in, hidden after a good one
    assert "showSignin(sub.textContent)" in js  # also after the OS logout message
