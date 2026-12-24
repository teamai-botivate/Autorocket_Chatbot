"""File cards (Excel / PDF / CSV created by the chatbot) and the server-rendered PDF buttons (static/app.js). Node-assisted, no browser."""
import json
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
JS = (ROOT / "static" / "app.js").read_text(encoding="utf-8")


def _slice(a: str, b: str) -> str:
    return JS[JS.index(a): JS.index(b)]


HELPERS = _slice("const PDF_MAX_ITEMS", "/* ==== files-helpers:end")
EL = JS[JS.index("const el = "): JS.index("\n", JS.index("const el = "))]
ICONS = JS[JS.index("const ICONS = {"): JS.index("\n", JS.index("function ic("))]
DOM_PART = _slice("function saveBlob", "/* ---------- PDF report (the browser's")  # saveBlob .. exportPdf (needs a DOM stub)

STUB = r"""
class Node {
  constructor(tag) { this.tagName = tag; this.children = []; this.attrs = {}; this.dataset = {}; this._cls = new Set(); this.textContent = ""; this.innerHTML = ""; this.hidden = false; this.disabled = false; this.title = ""; this.style = {};
    const s = this._cls; this.classList = { add: (...c) => c.forEach((x) => s.add(x)), remove: (...c) => c.forEach((x) => s.delete(x)), contains: (c) => s.has(c), toggle: (c, on) => { (on === undefined ? !s.has(c) : on) ? s.add(c) : s.delete(c); } }; }
  set className(v) { this._cls = new Set(String(v).split(/\s+/).filter(Boolean)); const s = this._cls; this.classList.add = (...c) => c.forEach((x) => s.add(x)); this.classList.remove = (...c) => c.forEach((x) => s.delete(x)); this.classList.contains = (c) => s.has(c); this.classList.toggle = (c, on) => { (on === undefined ? !s.has(c) : on) ? s.add(c) : s.delete(c); }; }
  get className() { return [...this._cls].join(" "); }
  append(...n) { n.forEach((x) => this.children.push(x)); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k]; }
  removeAttribute(k) { delete this.attrs[k]; }
  remove() {}
}
const document = { createElement: (t) => new Node(t), body: new Node("body") };
const saved = [], statuses = { status: { textContent: "" } };
let token = "TOK", saveCalls = 0;
function save() { saveCalls++; }
"""


def _node(prog: str):
    r = subprocess.run(["node", "-e", prog], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_kpi_blocks_become_tables_and_charts_are_dropped():
    out = _node(HELPERS + r"""
const c1 = 'Total is **27**.\n\n```kpi\n[{"label":"Total","value":27},{"label":"Active","value":25,"delta":"+2 this month"},{"label":"A|B","value":"x\\ny"}]\n```\n\nBasis: the Employee page.';
const c2 = 'Hi\n```chart\n{"type":"bar","labels":["a"],"series":[{"name":"s","data":[1]}]}\n```\nBye';
const c3 = 'Half\n```kpi\n[{"label":"x"';
const c4 = 'Bad json\n```kpi\nnot json\n```\nAfter';
process.stdout.write(JSON.stringify({ a: answerForPdf(c1), b: answerForPdf(c2), c: answerForPdf(c3), d: answerForPdf(c4), t: kpiBlockToTable([]), u: kpiBlockToTable([{label:"x",value:1}]) }));
""")
    assert "| Metric | Value |" in out["a"] and "| Active | 25 (+2 this month) |" in out["a"] and "| A\\|B | x y |" in out["a"]
    assert "Basis: the Employee page." in out["a"] and "```" not in out["a"] and out["a"].startswith("Total is **27**.")
    assert "(chart omitted)" in out["b"] and "```" not in out["b"] and out["b"].startswith("Hi") and out["b"].endswith("Bye")
    assert out["c"] == "Half" and "```" not in out["d"] and out["d"].endswith("After")
    assert out["t"] == "" and out["u"].splitlines()[2] == "| x | 1 |"


def test_pdf_payload_pairs_skips_errors_and_caps_at_60():
    out = _node(HELPERS + r"""
const msgs = [];
for (let i = 0; i < 70; i++) { msgs.push({ role: "user", content: "Q" + i }); msgs.push({ role: "assistant", content: "A" + i + "\n\n```kpi\n[{\"label\":\"n\",\"value\":" + i + "}]\n```" }); }
const idxs = msgs.map((m, i) => i).filter((i) => msgs[i].role === "assistant");
const many = pdfPayload(msgs, idxs, "AI HR Head", "Botivate", false);
const small = [{ role: "user", content: "  How many   active employees do we have?  " }, { role: "assistant", content: "25 **active**" }, { role: "user", content: "x" }, { role: "assistant", content: "boom", error: true }, { role: "user", content: "y" }, { role: "assistant", content: "   " }, { role: "assistant", content: "orphan answer" }];
const one = pdfPayload(small, [1], "AI HR Head", "Botivate Services LLP", true);
const all = pdfPayload(small, [1, 3, 5, 6], "AI HR Head", "", false);
const long = pdfPayload([{ role: "user", content: "q".repeat(300) }, { role: "assistant", content: "a" }], [1], "AI CFO", "", true);
process.stdout.write(JSON.stringify({ n: many.items.length, first: many.items[0], title: many.body.title, agent: many.body.agent, one: one.body, all: all.body.items.map((x) => [x.question, x.answer]), longTitle: long.body.title.length, keys: Object.keys(one.body) }));
""")
    assert out["n"] == 60 and out["first"]["question"] == "Q0" and "```" not in out["first"]["answer"] and "| n | 0 |" in out["first"]["answer"]
    assert out["title"] == "AI HR Head report" and out["agent"] == "AI HR Head"
    assert out["one"]["title"] == "How many active employees do we have?" and out["one"]["company"] == "Botivate Services LLP" and out["one"]["items"] == [{"question": "  How many   active employees do we have?  ", "answer": "25 **active**"}]
    assert out["all"] == [["  How many   active employees do we have?  ", "25 **active**"], ["", "orphan answer"]]  # error and blank answers skipped; no previous user message = empty question
    assert out["longTitle"] == 80 and sorted(out["keys"]) == ["agent", "company", "items", "title"]


def test_file_name_helpers_and_normalizing():
    out = _node(HELPERS + r"""
process.stdout.write(JSON.stringify({
  d1: nameFromDisposition('attachment; filename="overdue-tasks-2026-12-24.xlsx"'), d2: nameFromDisposition("attachment; filename*=UTF-8''Report%20%E2%82%B9.pdf"),
  d3: nameFromDisposition('attachment; filename="../../etc/passwd"'), d4: nameFromDisposition(null), safe: safeName('a/b\\c:d*e?.xlsx'),
  fb: pdfFallbackName("hr", new Date("2026-12-24T10:00:00Z")), fb2: pdfFallbackName("../x y"),
  nf: normalizeFile({ id: 7, name: "x.xlsx", format: "XLSX", rows: "2632", truncated: 1, evil: "<b>" }), bad1: normalizeFile({}), bad2: normalizeFile(null), nr: normalizeFile({ id: "a", rows: "abc" }),
  merged: mergeFile(mergeFile([], { id: "1" }), { id: "1" }).length, merged2: mergeFile(undefined, { id: "9" }).length,
  s1: fileSub({ rows: 2632, truncated: false }), s2: fileSub({ rows: 500, truncated: true }), s3: fileSub({ rows: 1 }), s4: fileSub({ rows: null }),
  t: [fileTypeInfo("xlsx").cls, fileTypeInfo("pdf").cls, fileTypeInfo("csv").cls, fileTypeInfo("zip").cls] }));
""")
    assert out["d1"] == "overdue-tasks-2026-12-24.xlsx" and out["d2"] == "Report ₹.pdf" and out["d3"] == ".._.._etc_passwd" and out["d4"] == ""
    assert out["safe"] == "a_b_c_d_e_.xlsx" and out["fb"] == "autorocket-hr-2026-12-24.pdf" and out["fb2"] == "autorocket-xy-" + out["fb2"].split("-", 2)[2]
    assert out["nf"] == {"id": "7", "name": "x.xlsx", "format": "xlsx", "rows": 2632, "truncated": True} and out["bad1"] is None and out["bad2"] is None and out["nr"]["rows"] is None
    assert out["merged"] == 1 and out["merged2"] == 1
    assert out["s1"] == "2,632 rows" and out["s2"] == "First 500 rows only" and out["s3"] == "1 row" and out["s4"] == ""
    assert out["t"] == ["xlsx", "pdf", "csv", "other"]


CARD_PROG = STUB + EL + "\n" + ICONS + "\n" + HELPERS + "\n" + DOM_PART + r"""
saveBlob = (blob, name) => { saved.push([blob.size, name]); };
const scen = async (status, body, headers) => {
  fetch = async (url, o) => ({ ok: status >= 200 && status < 300, status, url, headers: { get: (h) => (headers || {})[h] || null }, json: async () => { if (body === undefined) throw new Error("no json"); return body; }, blob: async () => ({ size: 5, type: "x" }) });
};
const find = (n, cls) => n.children.filter((c) => c && c.classList && c.classList.contains(cls))[0];
const out = {};
"""


def test_card_renders_safely_and_downloads():
    out = _node(CARD_PROG + r"""
const evil = { id: "f1", name: '<img src=x onerror=alert(1)>.xlsx', format: "xlsx", rows: 2632, truncated: false };
const card = fileCard(evil);
const [tile, meta, btn, note] = card.children;
out.cls = card.className; out.tile = tile.innerHTML.includes("<b>XLSX</b>"); out.nameText = meta.children[0].textContent; out.nameHtmlUsed = meta.children[0].innerHTML;
out.sub = meta.children[1].textContent; out.aria = btn.getAttribute("aria-label"); out.noteHidden = note.hidden; out.btnLabel = btn.lab.textContent;
await scen(200, undefined, { "Content-Disposition": 'attachment; filename="overdue-tasks.xlsx"' });
await btn.onclick();
out.saved = saved.slice(); out.after = [btn.disabled, btn.classList.contains("busy"), btn.lab.textContent];
await scen(404, { detail: "This file has expired. Ask again to create it." });
await btn.onclick(); await new Promise((r) => setTimeout(r, 2400));
out.expired = [card.classList.contains("expired"), btn.disabled, note.hidden, note.textContent, evil.expired, saveCalls];
// a card that was found expired earlier is re-rendered as expired, without any request
let calls = 0; fetch = async () => { calls++; return {}; };
const again = fileCard(evil); out.againExpired = [again.classList.contains("expired"), again.children[2].disabled, calls];
const pdfCard = fileCard({ id: "p", name: "r.pdf", format: "pdf", rows: 500, truncated: true });
out.pdfNotes = pdfCard.children[1].children.slice(1).map((c) => c.textContent);
process.stdout.write(JSON.stringify(out));
""")
    assert "fcard" in out["cls"] and "fx-xlsx" in out["cls"] and out["tile"] and out["sub"] == "2,632 rows" and out["noteHidden"] is True and out["btnLabel"] == "Download"
    assert out["nameText"] == '<img src=x onerror=alert(1)>.xlsx' and out["nameHtmlUsed"] == ""  # shown with textContent, never parsed as HTML
    assert out["aria"] == "Download " + '<img src=x onerror=alert(1)>.xlsx'
    assert out["saved"] == [[5, "overdue-tasks.xlsx"]] and out["after"] == [False, False, "Downloaded"]  # name from Content-Disposition; button usable again
    assert out["expired"][:4] == [True, True, False, "This file has expired. Ask again to create it."] and out["expired"][4] == "This file has expired. Ask again to create it." and out["expired"][5] >= 1
    assert out["againExpired"] == [True, True, 0]
    assert out["pdfNotes"] == ["First 500 rows only", "Ask for the Excel file to get every row"]


def test_download_errors_do_not_look_like_expiry():
    out = _node(CARD_PROG + r"""
const f = { id: "f2", name: "a.csv", format: "csv", rows: 3 };
const card = fileCard(f), btn = card.children[2], note = card.children[3];
await scen(401, { detail: "Sign-in required" }); await btn.onclick();
out.s401 = [note.textContent, btn.disabled, card.classList.contains("expired")];
await scen(500, { detail: "Boom" }); await btn.onclick();
out.s500 = [note.textContent, btn.disabled, card.classList.contains("expired")];
fetch = async () => { throw new TypeError("Failed to fetch"); }; await btn.onclick();
out.net = [note.textContent, btn.disabled, card.classList.contains("expired")];
const blk = filesBlock([{ id: "a", name: "a.xlsx", format: "xlsx", rows: 1 }, { id: "b", name: "b.pdf", format: "pdf", rows: 1 }, null, {}]);
out.cap = blk.children[0].textContent; out.cards = blk.children[1].children.length; out.none = filesBlock([]) === null && filesBlock(undefined) === null;
out.one = filesBlock([{ id: "a", name: "a.xlsx", format: "xlsx" }]).children[0].textContent;
process.stdout.write(JSON.stringify(out));
""")
    assert out["s401"] == ["Your session has expired. Open AI Chat again from AutoRocket.", False, False]
    assert out["s500"] == ["Boom", False, False]
    assert out["net"] == ["Could not download the file. Check your connection and try again.", False, False]
    assert out["cap"] == "You can download the files you asked for here." and out["cards"] == 2 and out["none"] is True
    assert out["one"] == "You can download the file you asked for here."


PDF_PROG = STUB + EL + "\n" + HELPERS + "\n" + DOM_PART + r"""
saveBlob = (blob, name) => { saved.push([blob.size, name]); };
let current = { agent: "hr", messages: [{ role: "user", content: "How many?" }, { role: "assistant", content: "25 active\n\n```kpi\n[{\"label\":\"a\",\"value\":1}]\n```" }] }, agentKey = "hr", meta = {}, company = "Botivate", printed = [];
const agentOf = (k) => ({ name: "AI HR Head" }), multiInfo = () => ({ multi: false }), $ = (id) => statuses[id] || (statuses[id] = { textContent: "" });
function openReport(idxs) { printed.push(idxs); }
const mk = () => { const b = new Node("button"); b.dataset.tip = "Download as PDF"; b.classList.add("act"); return b; };
const res = (ok, status, ct, cd, size) => ({ ok, status, headers: { get: (h) => (h === "Content-Type" ? ct : h === "Content-Disposition" ? cd : null) }, blob: async () => ({ size, type: ct }) });
const out = {}, sent = [];
"""


def test_server_pdf_export_and_print_fallback():
    out = _node(PDF_PROG + r"""
let b = mk(); fetch = async (url, o) => { sent.push([url, o.method, o.headers.Authorization, JSON.parse(o.body)]); return res(true, 200, "application/pdf", 'attachment; filename="hr-report.pdf"', 1234); };
await exportPdf([1], b);
out.ok = { sent: sent[0], saved: saved.slice(), printed: printed.length, busyAfter: [b.disabled, b.classList.contains("busy"), b.dataset.tip], pdfBusy };
const bad = [[false, 500, "application/json", null, 10], [true, 200, "text/html", null, 10], [true, 200, "application/pdf", null, 0]];
out.fallbacks = [];
for (const r of bad) { b = mk(); fetch = async () => res(...r); statuses.status.textContent = ""; await exportPdf([1], b); out.fallbacks.push([printed.length, statuses.status.textContent, b.disabled, pdfBusy]); }
fetch = async () => { throw new TypeError("Failed to fetch"); }; statuses.status.textContent = ""; await exportPdf([1], mk()); out.net = [printed.length, statuses.status.textContent];
fetch = async () => res(true, 200, "application/pdf", null, 5); saved.length = 0; await exportPdf([1], mk()); out.fname = saved[0][1].startsWith("autorocket-hr-") && saved[0][1].endsWith(".pdf");
current.messages = [{ role: "assistant", content: "  ", error: false }]; const n0 = printed.length; fetch = async () => { throw new Error("must not be called"); }; await exportPdf([0], mk()); out.empty = [printed.length - n0, statuses.status.textContent];
const top = new Node("button"); top.title = "Download this chat as a PDF report"; busyBtn(top, true); const t1 = [top.title, top.disabled]; busyBtn(top, false); out.topBtn = [t1, top.title, top.disabled];
process.stdout.write(JSON.stringify(out));
""")
    s = out["ok"]
    assert s["sent"][0] == "/api/export/pdf" and s["sent"][1] == "POST" and s["sent"][2] == "Bearer TOK"
    body = s["sent"][3]
    assert body["agent"] == "AI HR Head" and body["company"] == "Botivate" and body["title"] == "How many?" and body["items"][0]["question"] == "How many?" and "```" not in body["items"][0]["answer"]
    assert s["saved"] == [[1234, "hr-report.pdf"]] and s["printed"] == 0 and s["busyAfter"] == [False, False, "Download as PDF"] and s["pdfBusy"] is False
    for printed, status, disabled, busy in out["fallbacks"]:
        assert "Opening the print view instead" in status and disabled is False and busy is False
    assert [f[0] for f in out["fallbacks"]] == [1, 2, 3] and out["net"][0] == 4 and "print view" in out["net"][1]  # every failure falls back to the old print window
    assert out["fname"] is True and out["empty"] == [0, "Nothing to export yet."]
    assert out["topBtn"] == [["Preparing PDF…", True], "Download this chat as a PDF report", False]


def test_wiring_in_the_page():
    js = JS
    assert 'ev.type === "file"' in js and "live.files = mergeFile(live.files, nf)" in js and "ev.meta.files" in js  # SSE file events + done.meta.files
    assert "const fb = filesBlock(m.files)" in js and 'actBtn("doc", "Download as PDF", null)' in js and "exportPdf([idx], pb)" in js
    assert '$("pdfChatBtn").onclick' in js and "exportPdf(current.messages.map" in js
    assert "function openReport(idxs)" in js and "openReport(idxs)" in _slice("async function exportPdf", "/* ---------- PDF report (the browser's")  # old print window = fallback
    assert 'm.role === "user" && m.files' in js and "Files created for the user:" in js  # an assistant's file objects are never joined as user attachment names
    why = _slice("function whyPanel", "/* ---------- rendering")
    assert "\\u2713 Created " in why and "meta.files" in why
    for stmt in DOM_PART.replace("\r", "").replace("\n", " ").split(";"):
        if ".innerHTML" in stmt and "=" in stmt.split(".innerHTML", 1)[1][:3]:
            assert "f.name" not in stmt and "msg" not in stmt, stmt  # file names never go through innerHTML


def test_css_and_page_assets_for_the_cards():
    from app.main import app

    css = TestClient(app).get("/style.css").text
    for sel in (".fcard{", ".ftile{", ".fx-xlsx{", ".fx-pdf{", ".fx-csv{", ".fname{", ".fbtn{", ".fbtn.busy::before", ".fnote.err", ".fcard.expired", ".fcap{", ".act.busy::before", ".top-btn.busy .pi::after", "@keyframes spin"):
        assert sel in css, sel
    assert "@media (max-width:640px){.fcard{grid-template-columns:auto minmax(0,1fr)}" in css
