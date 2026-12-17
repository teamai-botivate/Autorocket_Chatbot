"use strict";
/* AutoRocket AI chat UI. Stateless server: conversations live in this browser (localStorage), nothing is written to any database. */
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const STORE = "ar_chatbot_convs_v1", KEYSTORE = "ar_chatbot_access_key", TOKENKEY = "ar_chatbot_token";
const SUGGESTIONS = [
  "How many active employees do we have?",
  "Show pending purchase orders with vendor and amount",
  "Today's attendance summary",
  "Top 5 customers by order value this month",
  "Which tasks are overdue, by person?",
  "Leads created this month by source",
];
let token = "", company = "", convs = [], current = null, busy = false, abortCtl = null, charts = [], agents = [], agentKey = null;

/* ---------- storage ---------- */
function load() { try { convs = JSON.parse(localStorage.getItem(STORE) || "[]"); } catch (e) { convs = []; } }
function save() {
  try {
    convs.sort((a, b) => b.ts - a.ts); convs = convs.slice(0, 40);
    localStorage.setItem(STORE, JSON.stringify(convs.map((c) => ({ ...c, messages: c.messages.slice(-60) }))));
  } catch (e) { /* storage full or blocked */ }
}
const uid = () => Math.random().toString(36).slice(2) + Date.now().toString(36);

/* ---------- session ---------- */
async function getSession() {
  let key = ""; try { key = sessionStorage.getItem(KEYSTORE) || ""; } catch (e) { /* ignore */ }
  const r = await fetch("/api/session", { headers: key ? { "x-access-key": key } : {} });
  const j = await r.json().catch(() => ({}));
  if (r.status === 401) { const err = new Error("ACCESS_KEY"); err.needKey = true; throw err; }
  if (!r.ok || !j.token) throw new Error(j.message || j.detail || "Could not start the session");
  company = j.company || "";
  return j.token;
}
async function boot() {
  try {
    token = await getSession();
    $("gate").hidden = true; $("status").textContent = "";
    const m = await (await fetch("/api/meta", { headers: { Authorization: "Bearer " + token } })).json().catch(() => ({}));
    $("modelTag").textContent = "Backend ready"; $("who").textContent = (m.name || "") + (m.role ? " · " + String(m.role).toLowerCase() : "") + (company ? " · " + company : "");
    const ag = await (await fetch("/api/agents", { headers: { Authorization: "Bearer " + token } })).json().catch(() => ({}));
    agents = ag.agents || [];
    if (!convs.length) load();
    renderAgentNav(); renderHome(); route();
  } catch (e) {
    if (e.needKey) { $("gate").hidden = false; if ($("keyIn").value) $("keyErr").textContent = "Wrong access key"; }
    else $("status").textContent = e.message;
  }
}
function claims() { try { return JSON.parse(decodeURIComponent(escape(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/"))))); } catch (e) { return {}; } }

/* ---------- safe markdown ---------- */
function esc(s) { return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }
function inline(s) {
  return esc(s).replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>").replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<i>$2</i>");
}
function md(src) {
  const lines = String(src || "").replace(/\r/g, "").split("\n");
  let out = "", i = 0;
  while (i < lines.length) {
    const l = lines[i];
    if (l.startsWith("```")) { const buf = []; i++; while (i < lines.length && !lines[i].startsWith("```")) buf.push(lines[i++]); i++; out += "<pre><code>" + esc(buf.join("\n")) + "</code></pre>"; continue; }
    if (/^\s*\|.*\|\s*$/.test(l) && i + 1 < lines.length && /^\s*\|?[\s:|-]+\|[\s:|-]*$/.test(lines[i + 1])) {
      const row = (r) => r.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      const head = row(l); i += 2; const body = [];
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) body.push(row(lines[i++]));
      out += "<table><thead><tr>" + head.map((c) => "<th>" + inline(c) + "</th>").join("") + "</tr></thead><tbody>" + body.map((r) => "<tr>" + r.map((c) => "<td>" + inline(c) + "</td>").join("") + "</tr>").join("") + "</tbody></table>";
      continue;
    }
    if (/^\s*([-*]|\d+\.)\s+/.test(l)) {
      const ord = /^\s*\d+\./.test(l); const items = [];
      while (i < lines.length && /^\s*([-*]|\d+\.)\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*([-*]|\d+\.)\s+/, ""));
      out += (ord ? "<ol>" : "<ul>") + items.map((x) => "<li>" + inline(x) + "</li>").join("") + (ord ? "</ol>" : "</ul>"); continue;
    }
    const h = /^(#{1,4})\s+(.*)$/.exec(l);
    if (h) { out += "<h" + (h[1].length + 2) + ">" + inline(h[2]) + "</h" + (h[1].length + 2) + ">"; i++; continue; }
    if (l.trim() === "") { i++; continue; }
    const p = []; while (i < lines.length && lines[i].trim() !== "" && !/^(```|#{1,4}\s|\s*([-*]|\d+\.)\s+|\s*\|)/.test(lines[i])) p.push(lines[i++]);
    if (!p.length) p.push(lines[i++]);
    out += "<p>" + inline(p.join("\n")).replace(/\n/g, "<br>") + "</p>";
  }
  return out;
}
// pulls ```kpi / ```chart JSON blocks out of the text (also hides a half-written one while streaming)
function splitBlocks(text) {
  const blocks = [];
  let t = String(text || "").replace(/```(kpi|chart)\s*\n([\s\S]*?)```/g, (m, kind, body) => {
    try { blocks.push({ kind, data: JSON.parse(body) }); } catch (e) { /* ignore invalid block */ }
    return "";
  });
  t = t.replace(/```(kpi|chart)[\s\S]*$/, "");
  return { text: t, blocks };
}
function renderBlocks(blocks, into) {
  blocks.forEach((b) => {
    try {
      if (b.kind === "kpi" && Array.isArray(b.data)) {
        const g = el("div", "kpis");
        b.data.slice(0, 6).forEach((k) => {
          const c = el("div", "kpi"); c.append(el("div", "l", String(k.label ?? "")), el("div", "v", String(k.value ?? "")));
          if (k.delta) c.append(el("div", "d " + (k.trend || ""), (k.trend === "up" ? "▲ " : k.trend === "down" ? "▼ " : "") + k.delta));
          g.append(c);
        });
        into.append(g);
      } else if (b.kind === "chart" && window.Chart && Array.isArray(b.data.series) && Array.isArray(b.data.labels) && ["bar", "line", "pie", "doughnut"].includes(b.data.type)) {
        const d = b.data, box = el("div", "chartbox"), cv = el("canvas"); box.append(cv); into.append(box);
        const pie = d.type === "pie" || d.type === "doughnut";
        const pal = ["#4f46e5", "#06b6d4", "#10b981", "#f59e0b", "#ef4444", "#8b5cf6", "#ec4899", "#14b8a6", "#64748b"];
        charts.push(new Chart(cv, { type: d.type, data: { labels: d.labels.slice(0, 24), datasets: d.series.slice(0, 6).map((s, n) => ({ label: s.name, data: (Array.isArray(s.data) ? s.data : []).slice(0, 24), backgroundColor: pie ? pal : pal[n % pal.length], borderColor: pie ? "#fff" : pal[n % pal.length], tension: 0.25 })) }, options: { responsive: true, maintainAspectRatio: false, plugins: { title: { display: !!d.title, text: d.title || "" } } } }));
      }
    } catch (e) { /* skip broken block */ }
  });
}

/* ---------- why panel ---------- */
function whyPanel(m, question) {
  const box = el("div", "whybox"), row = (k, v) => { const r = el("div", "wrow"); r.append(el("b", null, k), el("span", null, v)); box.append(r); };
  const used = m.trace || [], c = claims(), meta = m.meta || {};
  box.append(el("div", "wtitle", "Why you got this answer"));
  if (question) row("Your question", question.length > 160 ? question.slice(0, 160) + "…" : question);
  row("1. Login", "Signed in to AutoRocket as " + (c.name || "your account") + (c.role ? " (" + String(c.role).toLowerCase() + ")" : "") + ".");
  row("2. Company", (company || "Your company") + (c.tenantId ? " (id " + String(c.tenantId).slice(0, 8) + "…)" : "") + ". Every lookup is limited to this one company.");
  row("3. Database", "AutoRocket live database, read-only connection. Nothing was changed.");
  if (used.length) {
    const l = el("div", "wrow"); l.append(el("b", null, "4. Lookups")); const ul = el("ul");
    used.forEach((t) => {
      const name = t.name === "app_api" ? "AutoRocket screen: " + (t.label || t.source) : t.name === "describe_app_api" ? "Reading screen rules" : t.name === "run_sql" ? (t.label || "Data query") : t.name === "describe_tables" ? "Reading table definitions" : "Finding the right tables";
      const li = el("li", null, (t.ok ? "✓ " : "✗ ") + name + (t.rows != null ? " · " + t.rows + " row(s)" : "") + (t.ms != null ? " · " + (t.ms / 1000).toFixed(1) + " s" : ""));
      if (t.source) li.append(el("div", "meta-line", "Same data as the AutoRocket screen API " + t.source + " (read-only)"));
      if (t.sql) { const d = el("details", "sqld"), pre = el("pre"); pre.textContent = t.sql; d.append(el("summary", null, "Show SQL"), pre); li.append(d); }
      ul.append(li);
    });
    l.append(ul); box.append(l);
    const tb = [...new Set(used.flatMap((t) => t.tables || []))]; if (tb.length) row("5. Tables read", tb.join(", "));
    row("How", "The figures come from those lookups on your live data; the wording was written from the results.");
    if (used.some((t) => !t.ok)) row("Note", "One lookup failed or was rejected, and the assistant adjusted. If the answer looks incomplete, ask again.");
    if (c.role && !/ADMIN|COMPANY/i.test(String(c.role)) && !used.some((t) => t.sql)) row("SQL", "The exact SQL is shown to admins only.");
  } else row("How", "No company data was looked up for this reply, so do not treat it as a figure from your records.");
  const bits = [];
  if (meta.model) bits.push(meta.model);
  if (meta.usage) bits.push((meta.usage.input + (meta.usage.cache_read || 0)) + " in / " + meta.usage.output + " out tokens");
  if (meta.first_token_ms != null) bits.push("first word " + (meta.first_token_ms / 1000).toFixed(1) + " s");
  if (meta.total_ms != null) bits.push("total " + (meta.total_ms / 1000).toFixed(1) + " s");
  if (bits.length) box.append(el("div", "wfoot", bits.join(" · ")));
  return box;
}

/* ---------- rendering ---------- */
function renderMessages() {
  charts.forEach((c) => c.destroy()); charts = [];
  const box = $("messages"); box.textContent = "";
  const msgs = current ? current.messages : [];
  if (!msgs.length) { renderWelcome(box); return; }
  msgs.forEach((m, idx) => {
    const row = el("div", "msg " + m.role), b = el("div", "bubble");
    if (m.role === "user") b.textContent = m.content || "";
    else {
      if (m.error) b.classList.add("err");
      const sp = splitBlocks(m.content), body = el("div"); body.innerHTML = md(sp.text); b.append(body); renderBlocks(sp.blocks, b);
      if (m.stopped) b.append(el("div", "stopped", "(stopped)"));
      if (m.meta && !busy) {
        const a = el("div", "acts"), w = el("button", "why", "ⓘ Why this answer?"), panel = whyPanel(m, idx > 0 ? msgs[idx - 1].content : "");
        panel.hidden = true; w.onclick = () => { panel.hidden = !panel.hidden; w.classList.toggle("on", !panel.hidden); };
        a.append(w); b.append(a, panel);
      }
    }
    row.append(b); box.append(row);
  });
  box.scrollTop = box.scrollHeight;
}
function agentOf(key) { return agents.find((a) => a.key === key); }
function renderWelcome(box) {
  const a = agentOf(agentKey) || { name: "AutoRocket AI", icon: "🚀", color: "#4f39f6", tagline: "", suggestions: SUGGESTIONS };
  const w = el("div", "welcome"); const ic = el("div", "agent-ico", a.icon); ic.style.background = a.color;
  w.append(ic, el("h2", null, a.name), el("p", null, (a.tagline ? a.tagline + ". " : "") + "Ask anything about your company's data. Answers come from your live AutoRocket records (read-only) and match the AutoRocket screens."));
  const s = el("div", "sugs"); (a.suggestions && a.suggestions.length ? a.suggestions : SUGGESTIONS).forEach((q) => { const b = el("button", null, q); b.type = "button"; b.onclick = () => { $("input").value = q; send(); }; s.append(b); });
  w.append(s); box.append(w);
}
function renderConvs() {
  const box = $("convList"); box.textContent = ""; const q = $("search").value.trim().toLowerCase();
  convs.filter((c) => (!agentKey || (c.agent || "super") === agentKey) && (!q || (c.title || "").toLowerCase().includes(q))).forEach((c) => {
    const row = el("div", "conv" + (current && current.id === c.id ? " on" : "")), del = el("button", null, "🗑");
    row.append(el("span", "t", c.title || "New chat")); del.title = "Delete";
    del.onclick = (e) => { e.stopPropagation(); if (!confirm("Delete this chat?")) return; convs = convs.filter((x) => x.id !== c.id); if (current && current.id === c.id) current = null; save(); renderConvs(); renderMessages(); };
    row.onclick = () => { if (busy) return; if (location.hash !== "#/agent/" + (c.agent || "super")) { pendingConv = c.id; location.hash = "#/agent/" + (c.agent || "super"); return; } current = c; $("chatTitle").textContent = (agentOf(agentKey) || {}).name || "Chat"; closeNav(); renderConvs(); renderMessages(); };
    row.append(del); box.append(row);
  });
}
function newChat() { if (busy) return; current = null; $("status").textContent = ""; renderConvs(); renderMessages(); closeNav(); $("input").focus(); }
let pendingConv = null;
function closeNav() { $("sidebar").classList.remove("open"); $("backdrop").classList.remove("on"); }
function renderAgentNav() {
  const nav = $("agentNav"); nav.textContent = "";
  agents.forEach((a) => {
    const b = el("button", "nav-link" + (a.key === agentKey ? " active" : "")); b.type = "button";
    const ic = el("span", "nav-ico", a.icon); ic.style.background = a.color; b.append(ic, el("span", null, a.name));
    b.onclick = () => { if (busy) return; location.hash = "#/agent/" + a.key; };
    nav.append(b);
  });
}
function renderHome() {
  const g = $("agentGrid"); g.textContent = "";
  agents.forEach((a) => {
    const c = el("div", "advisor-card"), ic = el("div", "advisor-icon", a.icon); ic.style.background = a.color;
    const body = el("div"); body.append(el("h3", "advisor-title", a.name), el("p", "advisor-subtitle", a.tagline));
    body.append(el("div", "advisor-label", "Try asking"));
    const tags = el("div", "advisor-tags"); (a.suggestions || []).slice(0, 3).forEach((q) => tags.append(el("div", "advisor-tag", "• " + q))); body.append(tags);
    const open = el("button", "advisor-action", "Open Workspace"); open.type = "button"; open.onclick = () => { location.hash = "#/agent/" + a.key; };
    c.append(ic, body, open); g.append(c);
  });
}
function route() {
  const m = /^#\/agent\/([a-z_]+)/.exec(location.hash);
  const a = m && agentOf(m[1]);
  if (!a) {
    agentKey = null; current = null; $("home").hidden = false; $("workspace").hidden = true; $("chatsBox").hidden = true;
    $("eyebrow").textContent = "Manufacturing AI Command Center"; $("chatTitle").textContent = "Choose an AutoRocket AI department advisor";
    $("subtitle").hidden = false; renderAgentNav(); closeNav(); return;
  }
  agentKey = a.key; $("home").hidden = true; $("workspace").hidden = false; $("chatsBox").hidden = false; $("subtitle").hidden = true;
  $("eyebrow").textContent = "AI Agent Workspace"; $("chatTitle").textContent = a.name;
  current = pendingConv ? (convs.find((c) => c.id === pendingConv) || null) : null; pendingConv = null;
  renderAgentNav(); renderConvs(); renderMessages(); closeNav();
}

/* ---------- streaming ---------- */
function setBusy(b) { busy = b; $("sendBtn").hidden = b; $("stopBtn").hidden = !b; $("input").disabled = b; }
function friendlyTool(t) { return t.name === "app_api" ? (t.label || "Reading the AutoRocket screen") : t.name === "describe_app_api" ? "Reading screen rules" : t.name === "run_sql" ? (t.label || "Querying your data") : t.name === "describe_tables" ? "Reading table definitions" : "Finding the right tables"; }
async function send() {
  const text = $("input").value.trim(); if (busy || !text || !agentKey) return;
  $("status").textContent = "";
  if (!current) { current = { id: uid(), agent: agentKey, title: text.slice(0, 48), ts: Date.now(), messages: [] }; convs.unshift(current); }
  const history = current.messages.filter((m) => !m.error).slice(-20).map((m) => ({ role: m.role, content: m.content, memory: m.memory || undefined }));
  current.messages.push({ role: "user", content: text });
  $("input").value = ""; autosize(); renderConvs();
  await stream(text, history);
}
async function stream(text, history) {
  setBusy(true);
  const live = { role: "assistant", content: "" }; current.messages.push(live); renderMessages();
  const tools = {}; let shown = 0, finished = false, timer = null, drainOk = null;
  const calm = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const bubble = () => $("messages").lastElementChild && $("messages").lastElementChild.querySelector(".bubble");
  let stageOn = true, stageBusy = false; const queue = ["Thinking…"], sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const addStage = (t) => { if (t && queue[queue.length - 1] !== t) { queue.push(t); runStages(); } };
  const runStages = async () => {
    if (stageBusy) return; stageBusy = true;
    while (stageOn && queue.length) {
      const t = queue.shift(), b = bubble(), tl = b && b.querySelector(".stage .tl"); if (!tl) break;
      tl.classList.remove("out"); tl.textContent = "";
      for (let i = 1; i <= t.length && stageOn; i++) { tl.textContent = t.slice(0, i); await sleep(calm ? 0 : 16); }
      if (!stageOn) break;
      await sleep(queue.length ? 350 : 600);
      if (!queue.length) { await sleep(0); if (!queue.length) { await waitFor(() => queue.length || !stageOn, 15000); } }
      if (!stageOn) break;
      tl.classList.add("out"); await sleep(calm ? 0 : 260);
    }
    stageBusy = false;
  };
  const waitFor = async (fn, max) => { const t0 = Date.now(); while (!fn() && Date.now() - t0 < max) await sleep(60); };
  const paint = () => {
    const b = bubble(); if (!b) return;
    if (!shown && !live.content) {
      b.classList.add("bare");
      if (!b.querySelector(".stage")) { b.textContent = ""; const th = el("div", "thinking stage"), d = el("span", "dots"); d.innerHTML = "<i></i><i></i><i></i>"; th.append(d, el("span", "tl")); b.append(th); runStages(); }
    } else {
      if (b.classList.contains("bare")) { b.classList.remove("bare"); b.classList.add("pop"); stageOn = false; }
      b.textContent = "";
      const typing = !finished || shown < live.content.length; let part = live.content.slice(0, shown);
      if (typing && (part.match(/\*\*/g) || []).length % 2) part += "**";
      const sp = splitBlocks(part); let html = md(sp.text) || "<p>…</p>";
      if (typing) html = /<\/(p|li|td|th|h\d)>$/.test(html) ? html.replace(/(<\/(p|li|td|th|h\d)>)$/, '<span class="cursor"></span>$1') : html + '<span class="cursor"></span>';
      const d = el("div"); d.innerHTML = html; b.append(d);
    }
    $("messages").scrollTop = $("messages").scrollHeight;
  };
  const tick = () => {
    const len = live.content.length, backlog = len - shown;
    if (backlog > 0) {
      if (calm) shown = len; else { let n = 1 + Math.floor(backlog / 120); const re = /\S+\s*/g; re.lastIndex = shown; while (n-- > 0) { const m = re.exec(live.content); if (!m) { shown = len; break; } shown = re.lastIndex; } }
      paint();
    }
    if (shown >= len && finished) { clearInterval(timer); timer = null; paint(); if (drainOk) drainOk(); }
  };
  const kick = () => { if (!timer) timer = setInterval(tick, 24); };
  const drain = () => new Promise((ok) => { finished = true; if (shown >= live.content.length) { if (timer) { clearInterval(timer); timer = null; } paint(); ok(); } else { drainOk = ok; kick(); } });
  abortCtl = new AbortController(); paint();
  try {
    const res = await fetch("/api/chat", { method: "POST", headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" }, body: JSON.stringify({ message: text, history, company, agent: current.agent || agentKey }), signal: abortCtl.signal });
    if (res.status === 401) { token = ""; await boot(); throw new Error("Session expired. Please send again."); }
    if (!res.ok) { let m = "Request failed (" + res.status + ")"; try { const j = await res.json(); m = j.detail || j.message || m; } catch (e) { /* none */ } throw new Error(m); }
    const rd = res.body.getReader(), dec = new TextDecoder(); let buf = "";
    for (;;) {
      const { value, done } = await rd.read(); if (done) break;
      buf += dec.decode(value, { stream: true });
      let k; while ((k = buf.indexOf("\n\n")) >= 0) {
        const chunk = buf.slice(0, k); buf = buf.slice(k + 2);
        const dl = chunk.split("\n").find((x) => x.startsWith("data:")); if (!dl) continue;
        let ev; try { ev = JSON.parse(dl.slice(5)); } catch (e) { continue; }
        if (ev.type === "text") { live.content += ev.text; kick(); }
        else if (ev.type === "tool_start") { tools[ev.id] = { name: ev.name, label: "", done: false }; addStage(friendlyTool(tools[ev.id]) + "…"); }
        else if (ev.type === "tool_end") { if (tools[ev.id]) Object.assign(tools[ev.id], { done: true, ok: ev.ok, label: ev.label }); }
        else if (ev.type === "error") { live.content = live.content || ev.message; live.error = true; $("status").textContent = ev.message; }
        else if (ev.type === "done") { live.content = ev.content; live.trace = ev.trace; live.meta = ev.meta; live.memory = ev.memory; kick(); }
      }
    }
    await drain();
  } catch (e) {
    if (e.name === "AbortError") live.stopped = true; else { live.error = true; live.content = live.content || e.message; $("status").textContent = e.message; }
  } finally {
    stageOn = false; finished = true; shown = live.content.length; if (timer) { clearInterval(timer); timer = null; }
    abortCtl = null; setBusy(false); current.ts = Date.now(); save(); renderConvs(); renderMessages();
  }
}
function autosize() { const t = $("input"); t.style.height = "auto"; t.style.height = Math.min(t.scrollHeight, 160) + "px"; }

document.addEventListener("DOMContentLoaded", () => {
  $("newBtn").onclick = newChat;
  $("menuBtn").onclick = () => { $("sidebar").classList.toggle("open"); $("backdrop").classList.toggle("on"); };
  $("backdrop").onclick = closeNav;
  window.addEventListener("hashchange", () => { if (token) route(); });
  $("search").oninput = renderConvs;
  $("composer").onsubmit = (e) => { e.preventDefault(); send().catch((er) => { $("status").textContent = er.message; setBusy(false); }); };
  $("stopBtn").onclick = () => { if (abortCtl) abortCtl.abort(); };
  $("input").oninput = autosize;
  $("input").onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("composer").requestSubmit(); } };
  $("keyBtn").onclick = () => { const v = $("keyIn").value.trim(); if (!v) return; try { sessionStorage.setItem(KEYSTORE, v); } catch (e) { /* ignore */ } $("keyErr").textContent = ""; boot(); };
  $("keyIn").onkeydown = (e) => { if (e.key === "Enter") $("keyBtn").click(); };
  boot();
});
