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
let meta = {}, pending = [], rec = null, token = "", company = "", convs = [], current = null, busy = false, abortCtl = null, charts = [], agents = [], agentKey = null;

/* ---------- icons (inline SVG, no external files) ---------- */
const ICONS = {
  coin: '<circle cx="12" cy="12" r="9"/><path d="M14.5 9.5c-.5-1-1.5-1.5-2.5-1.5-1.4 0-2.5.8-2.5 2s1 1.7 2.5 2 2.5.8 2.5 2-1.1 2-2.5 2c-1 0-2-.5-2.5-1.5M12 6v2m0 8v2"/>',
  calc: '<rect x="5" y="3" width="14" height="18" rx="3"/><path d="M8 7h8M8 12h.01M12 12h.01M16 12h.01M8 16h.01M12 16h.01M16 16h.01"/>',
  gauge: '<path d="M4 17a8 8 0 1 1 16 0"/><path d="M12 17l4-5"/>',
  users: '<circle cx="9" cy="8" r="3.2"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6"/><circle cx="17" cy="9" r="2.5"/><path d="M17 14.5c2.4 0 4 1.8 4 4.5"/>',
  trend: '<path d="M3 17l6-6 4 4 8-8"/><path d="M15 7h6v6"/>',
  box: '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M12 12l8-4.5M12 12v9M12 12L4 7.5"/>',
  rocket: '<path d="M5 15c-1 1-1.5 3-1.5 5 2 0 4-.5 5-1.5"/><path d="M12 15l-3-3c1-4 4-8 11-8 0 7-4 10-8 11z"/><circle cx="15" cy="9" r="1.5"/>',
  compass: '<circle cx="12" cy="12" r="9"/><path d="M15.5 8.5l-2 5-5 2 2-5z"/>',
  spark: '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="M19 16v4M17 18h4"/>',
  attach: '<path d="M20 11.5l-8 8a5 5 0 0 1-7-7l8-8a3.3 3.3 0 0 1 4.7 4.7l-8 8a1.7 1.7 0 0 1-2.4-2.4l7.3-7.3"/>',
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  send: '<path d="M4 12l16-8-6 16-3-7z"/>',
  stop: '<rect x="7" y="7" width="10" height="10" rx="2"/>',
  copy: '<rect x="9" y="9" width="11" height="11" rx="2.5"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/>',
  refresh: '<path d="M20 11a8 8 0 1 0-2.3 6"/><path d="M20 5v6h-6"/>',
  chev: '<path d="M6 9l6 6 6-6"/>',
  x: '<path d="M6 6l12 12M18 6L6 18"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"/>',
  search: '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4 4"/>',
  build: '<path d="M4 21V5l8-2v18M12 9h8v12M7 9h2M7 13h2M7 17h2M15 13h2M15 17h2"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M19 5l-1.5 1.5M6.5 17.5L5 19"/>',
  moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5z"/>',
  doc: '<path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4M10 13h5M10 17h5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  chevl: '<path d="M15 6l-6 6 6 6"/>',
  chevr: '<path d="M9 6l6 6-6 6"/>',
  download: '<path d="M12 4v11m0 0l-4-4m4 4l4-4M5 20h14"/>',
  sheet: '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M4 9h16M4 15h16M10 9v12"/>',
  table: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 10h18M9 10v9"/>',
  alert: '<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18h.01"/>',
};
function ic(n, s, w) { s = s || 20; return '<svg viewBox="0 0 24 24" width="' + s + '" height="' + s + '" fill="none" stroke="currentColor" stroke-width="' + (w || 1.9) + '" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' + (ICONS[n] || "") + "</svg>"; }
/* the 9 agents: icon + gradient (the API only sends an emoji and one colour; unknown agents fall back to those) */
const AGENT_STYLE = { /* the same accent gradients as the AutoRocket OS Boardroom page (Tailwind 400/500 -> 600) */
  cfo: { i: "coin", c1: "#fbbf24", c2: "#eab308", short: "CFO" }, accountant: { i: "calc", c1: "#14b8a6", c2: "#0891b2", short: "Accountant" },
  coo: { i: "gauge", c1: "#3b82f6", c2: "#0284c7", short: "COO" }, hr: { i: "users", c1: "#8b5cf6", c2: "#c026d3", short: "HR" },
  sales: { i: "trend", c1: "#10b981", c2: "#16a34a", short: "Sales" }, purchase: { i: "box", c1: "#f97316", c2: "#ef4444", short: "Purchase" },
  implementer: { i: "rocket", c1: "#6366f1", c2: "#9333ea", short: "Implementer" }, strategy: { i: "compass", c1: "#f43f5e", c2: "#db2777", short: "Strategy" },
  super: { i: "spark", c1: "#334155", c2: "#0f172a", short: "Super" },
};
function agentLook(key, a) {
  const s = AGENT_STYLE[key] || {}, c1 = s.c1 || (a && a.color) || "#475569", c2 = s.c2 || c1;
  return { style: "--c1:" + c1 + ";--c2:" + c2, short: s.short || String((a && a.name) || key || "Agent").replace(/^AI\s+/i, ""), icon: (n) => (s.i ? ic(s.i, n || 20) : esc(String((a && a.icon) || "💬"))) };
}
function tileFor(span, key, a, size) { const look = agentLook(key, a); span.style.cssText = look.style; span.innerHTML = look.icon(size || 20); return span; }
function relTime(ts) {
  const d = Date.now() - (ts || 0), mins = Math.floor(d / 60000);
  if (!ts || mins < 1) return "Just now"; if (mins < 60) return mins + " min ago";
  const h = Math.floor(mins / 60); if (h < 24) return h + " h ago";
  const days = Math.floor(h / 24); if (days === 1) return "Yesterday";
  return days < 7 ? new Date(ts).toLocaleDateString("en-IN", { weekday: "short" }) : new Date(ts).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

/* ---------- theme: light / dark (theme.js sets the first value before paint) ---------- */
function setTheme(t, remember) {
  document.documentElement.setAttribute("data-theme", t);
  try { sessionStorage.setItem("ar_theme_forced", t); if (remember) localStorage.setItem("ar_theme", t); } catch (e) { /* storage blocked */ }
  const b = $("themeBtn"); if (b) { b.innerHTML = ic(t === "dark" ? "sun" : "moon", 20); b.setAttribute("aria-label", t === "dark" ? "Switch to light theme" : "Switch to dark theme"); b.title = t === "dark" ? "Light theme" : "Dark theme"; }
  if (charts.length && !busy) renderMessages();
}

/* ---------- storage ---------- */
/* Chats are kept per signed-in user (key = STORE + ":" + userId), so two people on one computer never see each other's chats.
   The old un-suffixed key is never read. Without a user id in the token nothing is persisted. */
let loadedFor = null;
function storeKey() { const c = claims(), u = c.userId || c.sub; return u ? STORE + ":" + u : ""; }
function load() { const k = storeKey(); loadedFor = k; if (!k) { convs = []; return; } try { convs = JSON.parse(localStorage.getItem(k) || "[]"); } catch (e) { convs = []; } }
function save() {
  const k = storeKey(); if (!k || k !== loadedFor) return;
  try {
    convs.sort((a, b) => b.ts - a.ts); convs = convs.slice(0, 40);
    localStorage.setItem(k, JSON.stringify(convs.map((c) => ({ ...c, messages: c.messages.slice(-60) }))));
  } catch (e) { /* storage full or blocked */ }
}
/* AutoRocket opens https://<domain>/workspace/<agent>?token=<JWT> (like AI Boardroom): turn it into the page's own route "/#/agent/<agent>", keeping ?token for handoffToken(). */
function workspaceUrl(pathname, search, hash) {
  const m = /^\/workspace\/([a-z_]+)\/?$/.exec(pathname || "");
  if (!m) return null;
  return "/" + (search || "") + (hash && hash !== "#" ? hash : "#/agent/" + m[1]);
}
/* The OS Boardroom page can open the chat with a first question: /workspace/<agent>?token=...&q=<text>. It is taken ONCE and removed from the address bar; it is then sent as an ordinary question of the signed-in user. */
let pendingQ = "";
function takeQuestion(search) { const m = /[?&]q=([^&#]*)/.exec(search || ""); if (!m) return ""; try { return decodeURIComponent(m[1].replace(/\+/g, " ")).replace(/\s+/g, " ").trim().slice(0, 4000); } catch (e) { return ""; } }
function dropQuestion() { const u = new URL(location.href); if (u.searchParams.has("q")) { pendingQ = takeQuestion(location.search); u.searchParams.delete("q"); history.replaceState(null, "", u.pathname + (u.search || "") + u.hash); } }
function normalizeUrl() { const u = workspaceUrl(location.pathname, location.search, location.hash); if (u) history.replaceState(null, "", u); }
const uid = () => Math.random().toString(36).slice(2) + Date.now().toString(36);

/* ---------- session ---------- */
/* AutoRocket "All Companies" (organisation) view: /api/meta says multi_company + the company names. Absent fields = single company, as before. */
function multiInfo(m) {
  const names = Array.isArray(m && m.companies) ? m.companies.map((c) => String(c && typeof c === "object" ? (c.name || c.id || "") : c || "")).filter(Boolean) : [];
  const count = names.length || Number(m && m.company_count) || 0;
  return { multi: !!(m && m.multi_company), n: count, names, label: "All Companies" + (count ? " (" + count + ")" : ""), title: names.join(", ") };
}
function applyMulti() {
  const mi = multiInfo(meta), pill = $("orgPill");
  pill.hidden = !mi.multi; $("orgTag").textContent = mi.multi ? mi.label : ""; pill.title = mi.multi ? (mi.title ? "Companies: " + mi.title : "All companies of your organisation") : "";
  $("coChip").hidden = mi.multi || !company; $("coName").textContent = company || "";
}
function renderUser() {
  const c = claims(), mi = multiInfo(meta), name = String(meta.name || c.name || "").trim();
  $("whoAv").textContent = (name[0] || "U").toUpperCase(); $("whoName").textContent = name || "Signed in";
  $("whoTier").textContent = meta.access ? meta.access.tier_label : meta.role ? String(meta.role).toLowerCase() : "";
  $("whoCo").textContent = mi.multi ? mi.label : company;
}
function clearUser() { $("whoAv").textContent = ""; $("whoName").textContent = ""; $("whoTier").textContent = ""; $("whoCo").textContent = ""; $("coName").textContent = ""; $("coChip").hidden = true; }
function parseJwt(t) { try { return JSON.parse(decodeURIComponent(escape(atob(t.split(".")[1].replace(/-/g, "+").replace(/_/g, "/"))))); } catch (e) { return {}; } }
/* Login from AutoRocket (like AI Boardroom): AutoRocket opens this page with ?token=<its JWT>. The token is kept for this tab only and removed from the address bar. */
function handoffToken() {
  const u = new URL(location.href); let t = u.searchParams.get("token") || "";
  if (t) { try { sessionStorage.setItem(TOKENKEY, t); } catch (e) { /* ignore */ } u.searchParams.delete("token"); history.replaceState(null, "", u.pathname + (u.search || "") + u.hash); }
  else { try { t = sessionStorage.getItem(TOKENKEY) || ""; } catch (e) { t = ""; } }
  if (!t) return "";
  const c = parseJwt(t);
  if (!c.exp || c.exp * 1000 < Date.now() + 5000) { try { sessionStorage.removeItem(TOKENKEY); } catch (e) { /* ignore */ } return "expired"; }
  return t;
}
async function getSession() {
  const h = handoffToken();
  if (h === "expired") throw new Error("Your AutoRocket session has expired. Please open AI Chat again from AutoRocket.");
  if (h) { company = ""; return h; }
  let key = ""; try { key = sessionStorage.getItem(KEYSTORE) || ""; } catch (e) { /* ignore */ }
  const r = await fetch("/api/session", { headers: key ? { "x-access-key": key } : {} });
  const j = await r.json().catch(() => ({}));
  if (r.status === 401) { const err = new Error("ACCESS_KEY"); err.needKey = true; throw err; }
  if (r.status === 503) throw new Error("Please open AI Chat from AutoRocket to sign in.");
  if (!r.ok || !j.token) throw new Error(j.message || j.detail || "Could not start the session");
  company = j.company || "";
  return j.token;
}
/* Not signed in (no token, expired token, demo login off): ONE clear screen instead of an empty chat */
function showSignin(msg) {
  $("signinP").textContent = msg || "This assistant opens from inside AutoRocket, so it knows who you are and shows only what you are allowed to see.";
  $("signinT").textContent = /expired/i.test(msg || "") ? "Your session has expired" : /signed out/i.test(msg || "") ? "You have been signed out" : "Please sign in from AutoRocket";
  $("signin").hidden = false; $("modelTag").textContent = "Not signed in"; const pill = document.querySelector(".status-pill"); if (pill) pill.hidden = true;
}
async function boot() {
  normalizeUrl(); dropQuestion();
  try {
    token = await getSession();
    $("signin").hidden = true; $("gate").hidden = true; $("status").textContent = ""; const sb = $("subtitle"); if (sb.dataset.orig) sb.textContent = sb.dataset.orig;
    const m = await (await fetch("/api/meta", { headers: { Authorization: "Bearer " + token } })).json().catch(() => ({}));
    meta = m || {}; if (!company && m.company) company = m.company;
    $("modelTag").textContent = "Live data · read-only"; $("who").title = (m.name || "") + (m.access ? " · " + m.access.tier_label : m.role ? " · " + String(m.role).toLowerCase() : "") + (multiInfo(meta).multi ? " · " + multiInfo(meta).label : company ? " · " + company : ""); applyMulti(); renderUser();
    $("micBtn").hidden = !(m.voice && window.MediaRecorder && navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
    const ag = await (await fetch("/api/agents", { headers: { Authorization: "Bearer " + token } })).json().catch(() => ({}));
    agents = ag.agents || [];
    if (loadedFor !== storeKey()) { convs = []; current = null; load(); }
    renderAgentNav(); renderHome(); route();
    if (pendingQ && agentKey && !busy) { const q = pendingQ; pendingQ = ""; $("input").value = q; autosize(); send().catch((er) => { $("status").textContent = er.message; setBusy(false); }); } else pendingQ = "";
  } catch (e) {
    if (e.needKey) { $("gate").hidden = false; if ($("keyIn").value) $("keyErr").textContent = "Wrong access key"; }
    else { $("status").textContent = e.message; if (!token) showSignin(e.message); }
  }
}
function claims() { return parseJwt(token); }

/* ---------- safe markdown ---------- */
function esc(s) { return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }
/* AutoRocket's own attendance selfies (S3 .../attendance-photos/...) show as small photos in the answer; every other link stays a text link. The CSP also only allows images from the trusted bucket. */
const SELFIE_RE = /^https:\/\/[a-z0-9.-]+\.amazonaws\.com\/attendance-photos\/[^\s"'<>]+\.(?:jpe?g|png|webp)(?:\?[^\s"'<>]*)?$/i;
function link(url, text) {
  const href = url.replace(/"/g, "%22").replace(/'/g, "%27");
  if (SELFIE_RE.test(url)) return '<a class="selfie" href="' + href + '" target="_blank" rel="noopener noreferrer" title="Open the photo"><img src="' + href + '" alt="Attendance selfie" loading="lazy" referrerpolicy="no-referrer"><span>' + text + "</span></a>";
  return '<a href="' + url.replace(/"/g, "%22").replace(/'/g, "%27") + '" target="_blank" rel="noopener noreferrer">' + text + "</a>";
}
function inline(s) {
  const keep = [], hold = (h) => "\u0000" + (keep.push(h) - 1) + "\u0000";
  const t = esc(s)
    .replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g, (m, txt, url) => hold(link(url, txt)))
    .replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, (m, pre, url) => pre + hold(link(url, url.length > 48 ? url.slice(0, 45) + "…" : url)));
  return t.replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>").replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<i>$2</i>").replace(/\u0000(\d+)\u0000/g, (m, i) => keep[+i]);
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
      out += '<div class="tablewrap"><table><thead><tr>' + head.map((c) => "<th>" + inline(c) + "</th>").join("") + "</tr></thead><tbody>" + body.map((r) => "<tr>" + r.map((c) => "<td" + (c.length <= 28 ? ' class="nw"' : "") + ">" + inline(c) + "</td>").join("") + "</tr>").join("") + "</tbody></table></div>";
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
function renderBlocks(blocks, into, ref) {
  blocks.forEach((b) => {
    try {
      if (b.kind === "kpi" && Array.isArray(b.data)) {
        const g = el("div", "kpis");
        b.data.slice(0, 6).forEach((k) => {
          const c = el("div", "kpi"); c.append(el("div", "l", String(k.label ?? "")), el("div", "v", String(k.value ?? "")));
          if (k.delta) c.append(el("div", "d " + (k.trend || ""), (k.trend === "up" ? "▲ " : k.trend === "down" ? "▼ " : "") + k.delta));
          g.append(c);
        });
        into.insertBefore(g, ref || null);
      } else if (b.kind === "chart" && window.Chart && Array.isArray(b.data.series) && Array.isArray(b.data.labels) && ["bar", "line", "pie", "doughnut"].includes(b.data.type)) {
        const d = b.data, box = el("div", "chartbox"), cv = el("canvas"); box.append(cv); into.insertBefore(box, ref || null);
        const cs = getComputedStyle(document.documentElement); Chart.defaults.color = cs.getPropertyValue("--muted").trim() || "#667085"; Chart.defaults.borderColor = cs.getPropertyValue("--line").trim() || "rgba(0,0,0,.1)";
        const pie = d.type === "pie" || d.type === "doughnut";
        const pal = ["#1447e6", "#06b6d4", "#10b981", "#f59e0b", "#ef4444", "#8b5cf6", "#ec4899", "#14b8a6", "#64748b"];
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
  const basis = takeBasis(splitBlocks(m.content).text).basis; if (basis) row("Basis", basis);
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
    ((meta.files && meta.files.length ? meta.files : m.files) || []).forEach((f) => { if (f && f.id) ul.append(el("li", null, "\u2713 Created " + f.name + (f.rows != null ? " (" + f.rows + " rows)" : ""))); });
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
function firstName() { return String((meta && meta.name) || claims().name || "").trim().split(/\s+/)[0] || ""; }
function agentOf(key) { return agents.find((a) => a.key === key); }
/* icon-only action buttons; the name shows as a tooltip on hover/focus (data-tip) */
function actBtn(icon, label, fn) { const b = el("button", "act"); b.type = "button"; b.setAttribute("aria-label", label); b.dataset.tip = label; b.innerHTML = ic(icon, 18); if (fn) b.onclick = fn; return b; }
/* "Basis: ..." is the last paragraph of a figure answer; the chat shows it inside "Why this answer?" instead of under the answer */
function takeBasis(text) {
  const raw = String(text || ""), parts = raw.replace(/\s+$/, "").split(/\n{2,}/), head = /^\s*(?:\*\*)?\s*Basis\s*(?:\*\*)?\s*[:\-\u2013]/i;
  let at = -1; for (let k = parts.length - 1; k >= 0; k--) if (head.test(parts[k])) { at = k; break; } /* the Basis paragraph, wherever it is (a closing question may follow it) */
  if (at < 0) return { text: raw, basis: "" };
  const m = /^\s*(?:\*\*)?\s*Basis\s*(?:\*\*)?\s*[:\-\u2013]\s*(?:\*\*)?\s*([\s\S]*)$/i.exec(parts[at]);
  return { text: parts.filter((_, k) => k !== at).join("\n\n"), basis: m[1].replace(/\*\*/g, "").trim() };
}
async function copyAnswer(m, btn) {
  const text = splitBlocks(m.content).text.trim(); let ok = false;
  try { await navigator.clipboard.writeText(text); ok = true; } catch (e) {
    try { const t = document.createElement("textarea"); t.value = text; t.style.cssText = "position:fixed;opacity:0"; document.body.append(t); t.select(); ok = document.execCommand("copy"); t.remove(); } catch (e2) { ok = false; }
  }
  const old = btn.dataset.tip; btn.dataset.tip = ok ? "Copied" : "Copy failed"; btn.classList.toggle("on", ok); btn.classList.add("show");
  setTimeout(() => { btn.dataset.tip = old; btn.classList.remove("on", "show"); }, 1600);
}
/* Regenerate: ask the same question again (only for the last answer); the old answer is replaced. */
async function regenerate(idx) {
  if (busy || !current) return;
  const msgs = current.messages, prev = msgs[idx - 1];
  if (!prev || prev.role !== "user" || idx !== msgs.length - 1 || (prev.files && prev.files.length)) return;
  const text = prev.content, history = historyFrom(msgs.slice(0, idx - 1));
  msgs.splice(idx - 1, 2); msgs.push({ role: "user", content: text }); $("status").textContent = ""; renderConvs();
  await stream(text, history, []);
}
function renderMessages() {
  charts.forEach((c) => c.destroy()); charts = [];
  const box = $("messages"); box.textContent = "";
  const msgs = current ? current.messages : [];
  if (!msgs.length) { renderWelcome(box); return; }
  const akey = (current && current.agent) || agentKey, aobj = agentOf(akey) || {};
  msgs.forEach((m, idx) => {
    const row = el("div", "msg " + m.role), b = el("div", "bubble");
    if (m.role === "user") {
      b.textContent = m.content || "";
      if (m.files && m.files.length) { const fc = el("div", "fchips"); m.files.forEach((n) => { const ch = el("span", "chip"); ch.innerHTML = ic("attach", 14); ch.append(n); fc.append(ch); }); b.append(fc); }
      row.append(b);
    } else {
      if (m.error) b.classList.add("err");
      const sp = splitBlocks(m.content); sp.text = takeBasis(sp.text).text; const body = el("div"); body.innerHTML = md(sp.text); b.append(body); renderBlocks(sp.blocks, body, body.children[1] || null); /* KPI cards and charts sit right after the first paragraph */
      if (m.stopped) b.append(el("div", "stopped", "(stopped)"));
      const nm = el("div", "ai-name"); nm.append(aobj.name || "AutoRocket AI"); if (m.meta && m.meta.total_ms != null) nm.append(el("small", null, (m.meta.total_ms / 1000).toFixed(1) + " s"));
      const wrap = el("div", "ai-body"); wrap.append(nm, b); const fb = filesBlock(m.files); if (fb) wrap.append(fb);
      if (!busy && !m.error && m.content) {
        const a = el("div", "acts"), prev = idx > 0 ? msgs[idx - 1] : null; let cp = null;
        cp = actBtn("copy", "Copy", () => copyAnswer(m, cp)); a.append(cp);
        if (idx === msgs.length - 1 && prev && prev.role === "user" && !(prev.files && prev.files.length)) a.append(actBtn("refresh", "Regenerate", () => regenerate(idx)));
        const pb = actBtn("doc", "Download as PDF", null); pb.onclick = () => exportPdf([idx], pb); a.append(pb);
        if (m.meta && Array.isArray(m.meta.consulted) && m.meta.consulted.length) {
          const cr = el("div", "consulted"); cr.append(el("span", "cl-t", "Consulted:"));
          m.meta.consulted.forEach((c) => { const chip = el("span", "cc"), tile = el("span", "cct"); tileFor(tile, c.key, c, 14); chip.append(tile, el("span", null, c.name)); cr.append(chip); });
          wrap.append(cr);
        }
        wrap.append(a);
        if (m.meta) {
          const w = actBtn("chev", "Why this answer?", null), panel = whyPanel(m, prev ? prev.content : "");
          panel.hidden = true; w.onclick = () => { panel.hidden = !panel.hidden; w.classList.toggle("on", !panel.hidden); if (!panel.hidden) panel.scrollIntoView({ block: "nearest", behavior: "smooth" }); };
          a.append(w); wrap.append(panel);
        }
      }
      row.append(tileFor(el("span", "av"), akey, aobj, 20), wrap);
    }
    box.append(row);
  });
  box.scrollTop = box.scrollHeight;
}
function renderWelcome(box) {
  const a = agentOf(agentKey) || { name: "AutoRocket AI", icon: "🚀", color: "#475569", tagline: "", suggestions: SUGGESTIONS };
  const w = el("div", "welcome"), tile = tileFor(el("div", "agent-ico"), agentKey, a, 38), first = firstName();
  const h = el("h2"); h.append(first ? "Hi " + first + ", I'm your " : "I'm your "); h.append(el("span", "grad-text", a.name)); h.append(".");
  w.append(tile, h, el("p", null, (a.tagline ? a.tagline + ". " : "") + "I read your live AutoRocket data (read-only) and show where each number comes from."));
  const s = el("div", "sugs"); (a.suggestions && a.suggestions.length ? a.suggestions : SUGGESTIONS).slice(0, 4).forEach((q) => { const b = el("button", "chip"); b.type = "button"; b.innerHTML = ic("arrow", 16); b.append(q); b.onclick = () => { $("input").value = q; send(); }; s.append(b); });
  w.append(s); const mi = multiInfo(meta);
  if (mi.multi) w.append(el("p", "multi-note", "Answers cover all " + (mi.n || "your") + " companies of your organisation, company by company, with a total where it makes sense. To see one company, pick it in AutoRocket's company switcher and open AI Chat again."));
  box.append(w);
}
function renderConvs() {
  const box = $("convList"); box.textContent = ""; const q = $("search").value.trim().toLowerCase();
  $("chatCount").textContent = convs.length ? String(convs.length) : "";
  const shown = convs.filter((c) => !q || (c.title || "").toLowerCase().includes(q) || ((agentOf(c.agent || "super") || {}).name || "").toLowerCase().includes(q));
  if (!shown.length) box.append(el("p", "empty-s", q ? "No chats match your search." : "No chats yet. Ask anything to start one."));
  shown.forEach((c) => {
    const row = el("div", "conv" + (current && current.id === c.id ? " on" : "")), del = el("button", "del");
    const ag = agentOf(c.agent || "super") || { name: "Agent", icon: "💬", color: "#667085" }, ic1 = tileFor(el("span", "cagent"), c.agent || "super", ag, 18); ic1.title = ag.name;
    const tx = el("div", "ctext"), cl = el("span", "cl"); cl.append(ag.name + " · " + relTime(c.ts)); tx.append(el("span", "t", c.title || "New chat"), cl); row.append(ic1, tx);
    del.type = "button"; del.title = "Delete"; del.setAttribute("aria-label", "Delete chat"); del.innerHTML = ic("x", 16);
    del.onclick = (e) => { e.stopPropagation(); askDelete(c, ag); };
    row.onclick = () => { if (busy) return; if (location.hash !== "#/agent/" + (c.agent || "super")) { pendingConv = c.id; location.hash = "#/agent/" + (c.agent || "super"); return; } current = c; $("chatTitle").textContent = (agentOf(agentKey) || {}).name || "Chat"; closeNav(); renderConvs(); renderMessages(); };
    row.append(del); box.append(row);
  });
}
/* delete confirmation as an in-page card (a native confirm dialog is blocked inside the OS popup) */
function askDelete(c, ag) {
  if ($("dlgDelete")) return;
  const back = el("div", "modal-back"), card = el("div", "modal-card"), prevFocus = document.activeElement;
  back.id = "dlgDelete"; card.setAttribute("role", "dialog"); card.setAttribute("aria-modal", "true"); card.setAttribute("aria-labelledby", "dlgDelT");
  const ico = el("div", "modal-ico"); ico.innerHTML = ic("trash", 24);
  const h = el("h3", null, "Delete this chat?"); h.id = "dlgDelT";
  const t = el("div", "modal-chat"), tile = tileFor(el("span", "cagent"), c.agent || "super", ag, 18); tile.title = ag.name;
  const tt = el("div", "ctext"); tt.append(el("span", "t", c.title || "New chat"), el("span", "cl", ag.name + " \u00b7 " + relTime(c.ts))); t.append(tile, tt);
  const p = el("p", null, "This removes the chat from this browser. It cannot be undone.");
  const row = el("div", "modal-actions"), no = el("button", "btn-ghost", "Cancel"), yes = el("button", "btn-danger", "Delete chat");
  no.type = yes.type = "button";
  const close = () => { document.removeEventListener("keydown", onKey, true); back.remove(); try { if (prevFocus && prevFocus.focus) prevFocus.focus(); } catch (e) { /* ignore */ } };
  const onKey = (e) => { if (e.key === "Escape") { e.stopPropagation(); close(); } else if (e.key === "Tab") { const f = [no, yes], i = f.indexOf(document.activeElement); e.preventDefault(); f[(i + (e.shiftKey ? -1 : 1) + f.length) % f.length].focus(); } };
  no.onclick = close; back.onclick = (e) => { if (e.target === back) close(); };
  yes.onclick = () => { close(); convs = convs.filter((x) => x.id !== c.id); if (current && current.id === c.id) current = null; save(); renderConvs(); renderMessages(); };
  row.append(no, yes); card.append(ico, h, t, p, row); back.append(card); document.body.append(back);
  document.addEventListener("keydown", onKey, true); no.focus();
}
function newChat() { if (busy) return; current = null; $("status").textContent = ""; renderConvs(); renderMessages(); closeNav(); $("input").focus(); }
let pendingConv = null;
function closeNav() { $("sidebar").classList.remove("open"); $("backdrop").classList.remove("on"); }
function renderAgentNav() {
  const nav = $("agentNav"); nav.textContent = "";
  agents.forEach((a) => {
    const look = agentLook(a.key, a), b = el("button", "arow"); b.type = "button"; b.style.cssText = look.style; b.setAttribute("aria-current", String(a.key === agentKey)); b.title = a.name;
    const av = el("span", "av"); av.innerHTML = look.icon(18); b.append(av, el("span", "txt", look.short));
    b.onclick = () => { if (busy) return; location.hash = "#/agent/" + a.key; };
    nav.append(b);
  });
}
function renderHome() {
  const g = $("agentGrid"); g.textContent = ""; const first = firstName(), hr = new Date().getHours();
  $("homeHi").textContent = first ? "Good " + (hr < 12 ? "morning" : hr < 17 ? "afternoon" : "evening") + ", " + first : "AI Agent Workspaces";
  agents.forEach((a) => {
    const look = agentLook(a.key, a), c = el("div", "advisor-card"), ic2 = el("div", "advisor-icon"); c.style.cssText = look.style; ic2.innerHTML = look.icon(26);
    const body = el("div"); body.append(el("h3", "advisor-title", a.name), el("p", "advisor-subtitle", a.tagline));
    body.append(el("div", "advisor-label", "Try asking"));
    const tags = el("div", "advisor-tags"); (a.suggestions || []).slice(0, 2).forEach((q) => tags.append(el("div", "advisor-tag", q))); body.append(tags);
    const open = el("button", "advisor-action"); open.type = "button"; open.innerHTML = "Open " + ic("arrow", 18); open.setAttribute("aria-label", "Open " + a.name); open.onclick = () => { location.hash = "#/agent/" + a.key; };
    c.append(ic2, body, el("span", "grow"), open); g.append(c);
  });
}
function setTop(a) {
  const t = $("topAv");
  if (a) tileFor(t, a.key, a, 20); else { t.style.cssText = "--c1:#334155;--c2:#0f172a"; t.innerHTML = ic("spark", 20); }
}
function route() {
  const m = /^#\/agent\/([a-z_]+)/.exec(location.hash);
  const a = m && agentOf(m[1]);
  if (!a) {
    agentKey = null; current = null; $("home").hidden = false; $("workspace").hidden = true; $("chatsBox").hidden = false; $("newBtn").hidden = true; renderConvs();
    $("pdfChatBtn").hidden = true; $("chatTitle").textContent = "AutoRocket AI agents"; const sb = $("subtitle"); sb.textContent = sb.dataset.orig || ""; sb.hidden = false; setTop(null);
    renderAgentNav(); closeNav(); return;
  }
  agentKey = a.key; $("home").hidden = true; $("workspace").hidden = false; $("chatsBox").hidden = false; $("newBtn").hidden = false;
  $("chatTitle").textContent = a.name; $("subtitle").textContent = a.tagline || ""; $("subtitle").hidden = false; $("pdfChatBtn").hidden = false; setTop(a);
  current = pendingConv ? (convs.find((c) => c.id === pendingConv) || null) : null; pendingConv = null;
  renderAgentNav(); renderConvs(); renderMessages(); closeNav();
}

/* ---------- streaming ---------- */
function setBusy(b) { busy = b; $("sendBtn").hidden = b; $("stopBtn").hidden = !b; $("input").disabled = b; $("attachBtn").disabled = b; $("micBtn").disabled = b || !!(rec && rec.transcribing); $("composer").classList.toggle("busy", b); }
function friendlyTool(t) { return t.name === "app_api" ? (t.label || "Reading the AutoRocket screen") : t.name === "describe_app_api" ? "Reading screen rules" : t.name === "run_sql" ? (t.label || "Querying your data") : t.name === "describe_tables" ? "Reading table definitions" : "Finding the right tables"; }
function historyFrom(arr) { return arr.filter((m) => !m.error).slice(-20).map((m) => ({ role: m.role, content: m.content + (m.role === "user" && m.files && m.files.length ? "\n[The user attached: " + m.files.join(", ") + "]" : "") + (m.role === "assistant" && m.files && m.files.length ? "\n[Files created for the user: " + m.files.map((f) => f.name + " (" + (f.rows != null ? f.rows + " rows" : f.format) + ")").join(", ") + "]" : ""), memory: m.memory || undefined })); }
async function send() {
  let text = $("input").value.trim(); if (busy || (!text && !pending.length) || !agentKey) return;
  if (!text) text = "Please review the attached file" + (pending.length > 1 ? "s" : "") + " and summarise the key points.";
  const files = pending.splice(0), fnames = files.map((f) => f.name); renderChips();
  $("status").textContent = "";
  if (!current) { current = { id: uid(), agent: agentKey, title: text.slice(0, 48), ts: Date.now(), messages: [] }; convs.unshift(current); }
  const history = historyFrom(current.messages);
  current.messages.push({ role: "user", content: text, files: fnames.length ? fnames : undefined });
  $("input").value = ""; autosize(); renderConvs();
  await stream(text, history, files);
}
async function stream(text, history, files) {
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
      const sp = splitBlocks(part); sp.text = takeBasis(sp.text).text; let html = md(sp.text) || "<p>…</p>";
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
    const res = await fetch("/api/chat", { method: "POST", headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" }, body: JSON.stringify({ message: text, history, company, agent: current.agent || agentKey, attachments: (files || []).map((f) => ({ name: f.name, mime: f.mime, data: f.data })) }), signal: abortCtl.signal });
    if (res.status === 401) { token = ""; await boot(); throw new Error("Session expired. Please send again."); }
    if (res.status === 413) throw new Error("The server did not accept a request this large. Attach a smaller file (the admin can raise the server upload limit)."); if (!res.ok) { let m = "Request failed (" + res.status + ")"; try { const j = await res.json(); m = j.detail || j.message || m; } catch (e) { /* none */ } throw new Error(m); }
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
        else if (ev.type === "consulting") { const nm = (ev.agents || []).map((a) => a.name).join(" and "); if (nm) addStage("Asking " + nm + (ev.purpose ? ": " + ev.purpose : "") + "…"); }
        else if (ev.type === "file") { const nf = normalizeFile(ev); if (nf) live.files = mergeFile(live.files, nf); }
        else if (ev.type === "tool_end") { if (tools[ev.id]) Object.assign(tools[ev.id], { done: true, ok: ev.ok, label: ev.label }); }
        else if (ev.type === "error") { live.content = live.content || ev.message; live.error = true; $("status").textContent = ev.message; }
        else if (ev.type === "done") { live.content = ev.content; live.trace = ev.trace; live.meta = ev.meta; live.memory = ev.memory; ((ev.meta && ev.meta.files) || []).forEach((x) => { const nf = normalizeFile(x); if (nf) live.files = mergeFile(live.files, nf); }); kick(); }
      }
    }
    await drain();
  } catch (e) {
    if (e.name === "AbortError") live.stopped = true; else { live.error = true; live.content = live.content || e.message; $("status").textContent = e.message; }
  } finally {
    stageOn = false; finished = true; shown = live.content.length; if (timer) { clearInterval(timer); timer = null; }
    abortCtl = null; setBusy(false); if (current) { current.ts = Date.now(); save(); } renderConvs(); renderMessages();
  }
}

/* ---------- attachments ---------- */
const ALLOWED_EXT = /\.(pdf|png|jpe?g|gif|webp|xlsx|xlsm|csv|tsv|txt|md|json)$/i;
function renderChips() {
  const box = $("chips"); box.textContent = ""; box.hidden = !pending.length;
  pending.forEach((f, i) => {
    const c = el("span", "chip"), x = el("button", null, "×"), lab = el("span"); x.type = "button"; x.title = "Remove"; x.setAttribute("aria-label", "Remove " + f.name); x.onclick = () => { pending.splice(i, 1); renderChips(); };
    lab.textContent = f.name; c.innerHTML = ic("attach", 15); c.append(lab, x); box.append(c);
  });
}
function readFile(f) {
  return new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(",")[1] || ""); r.onerror = () => no(new Error("Could not read " + f.name)); r.readAsDataURL(f); });
}
async function addFiles(list) {
  const max = (meta.max_upload_mb || 50) * 1024 * 1024; $("status").textContent = "";
  for (const f of Array.from(list || [])) {
    if (pending.length >= 4) { $("status").textContent = "You can attach up to 4 files."; break; }
    if (!ALLOWED_EXT.test(f.name)) { $("status").textContent = f.name + ": unsupported file type. Use PDF, image, Excel, CSV or text."; continue; }
    if (f.size > max) { $("status").textContent = f.name + ": too large (limit " + (meta.max_upload_mb || 50) + " MB)."; continue; }
    try { pending.push({ name: f.name, mime: f.type || "", data: await readFile(f) }); } catch (e) { $("status").textContent = e.message; }
  }
  renderChips();
}

/* ---------- voice (record, then AssemblyAI turns it into text on the server) ---------- */
function micUi(state, secs) {
  const b = $("micBtn"); b.classList.toggle("rec", state === "rec"); b.classList.toggle("wait", state === "wait");
  b.innerHTML = state === "rec" ? ic("stop", 18) + "<span>" + Math.floor(secs / 60) + ":" + String(secs % 60).padStart(2, "0") + "</span>" : state === "wait" ? '<span class="dots"><i></i><i></i><i></i></span>' : ic("mic", 22);
  b.title = state === "rec" ? "Stop and transcribe" : "Speak your question"; b.setAttribute("aria-label", b.title);
}
async function toggleMic() {
  if (rec && rec.transcribing) return;
  if (rec) { rec.stop(); return; }
  $("status").textContent = "";
  let stream; try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch (e) { $("status").textContent = "Microphone permission is needed for voice input."; return; }
  const type = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"].find((t) => MediaRecorder.isTypeSupported(t)) || "";
  const mr = new MediaRecorder(stream, type ? { mimeType: type } : undefined), chunks = []; let secs = 0;
  const st = { transcribing: false, stop() { if (mr.state !== "inactive") mr.stop(); } };
  rec = st; micUi("rec", 0);
  const tm = setInterval(() => { secs++; micUi("rec", secs); if (secs >= 110) st.stop(); }, 1000);
  mr.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); };
  mr.onstop = async () => {
    clearInterval(tm); stream.getTracks().forEach((t) => t.stop()); st.transcribing = true; micUi("wait");
    try {
      const blob = new Blob(chunks, { type: mr.mimeType || "audio/webm" });
      const r = await fetch("/api/transcribe", { method: "POST", headers: { Authorization: "Bearer " + token, "Content-Type": blob.type }, body: blob });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.detail || "Voice input failed");
      const i = $("input"); i.value = (i.value ? i.value.trimEnd() + " " : "") + j.text; autosize(); i.focus();
    } catch (e) { $("status").textContent = e.message; }
    finally { rec = null; micUi("idle"); }
  };
  mr.start();
}

/* ---------- files the chatbot created (Excel / PDF / CSV) + server-rendered PDF ---------- */
/* ==== files-helpers:start (pure functions, no DOM access: unit-tested with node) ==== */
const PDF_MAX_ITEMS = 60, EXPIRED_MSG = "This file has expired. Ask again to create it.";
function kpiBlockToTable(data) {
  if (!Array.isArray(data) || !data.length) return "";
  const cell = (v) => String(v == null ? "" : v).replace(/\|/g, "\\|").replace(/\s+/g, " ").trim();
  const rows = data.slice(0, 10).filter((k) => k && typeof k === "object").map((k) => "| " + cell(k.label) + " | " + cell(k.value) + (k.delta ? " (" + cell(k.delta) + ")" : "") + " |");
  return rows.length ? "| Metric | Value |\n|---|---|\n" + rows.join("\n") : "";
}
/* the answer text for the server PDF: ```kpi blocks become a small table, chart blocks are dropped; the Basis paragraph stays */
function answerForPdf(content) {
  let t = String(content || "");
  t = t.replace(/```kpi\s*\n([\s\S]*?)```/g, (m, body) => { try { const tb = kpiBlockToTable(JSON.parse(body)); return tb ? "\n\n" + tb + "\n\n" : ""; } catch (e) { return ""; } });
  t = t.replace(/```chart\s*\n[\s\S]*?```/g, "\n\n(chart omitted)\n\n");
  t = t.replace(/```(?:kpi|chart)[\s\S]*$/, "");
  return t.replace(/\n{3,}/g, "\n\n").trim();
}
function pdfItems(msgs, idxs) {
  const out = [];
  for (const i of idxs || []) {
    const m = msgs[i]; if (!m || m.role !== "assistant" || m.error || !String(m.content || "").trim()) continue;
    const answer = answerForPdf(m.content); if (!answer) continue;
    const prev = i > 0 ? msgs[i - 1] : null;
    out.push({ question: prev && prev.role === "user" ? String(prev.content || "").slice(0, 2000) : "", answer });
    if (out.length >= PDF_MAX_ITEMS) break;
  }
  return out;
}
function pdfPayload(msgs, idxs, agentName, companyLabel, single) {
  const items = pdfItems(msgs, idxs), q = items.length === 1 ? items[0].question.replace(/\s+/g, " ").trim() : "";
  const title = single && q ? q.slice(0, 80) : (agentName || "AutoRocket AI") + " report";
  return { items, body: { title, agent: agentName || "AutoRocket AI", company: companyLabel || "", items } };
}
function safeName(n) { return String(n || "").replace(/[\\/:*?"<>|\u0000-\u001f]/g, "_").trim().slice(0, 150) || "download"; }
function nameFromDisposition(h) {
  const s = String(h || ""); let m = /filename\*\s*=\s*(?:UTF-8|utf-8)''([^;]+)/.exec(s);
  if (m) { try { return safeName(decodeURIComponent(m[1].trim())); } catch (e) { /* fall through */ } }
  m = /filename\s*=\s*"([^"]+)"/.exec(s) || /filename\s*=\s*([^;]+)/.exec(s);
  return m ? safeName(m[1].trim()) : "";
}
function pdfFallbackName(agent, d) { return "autorocket-" + (String(agent || "chat").replace(/[^a-z0-9_-]/gi, "") || "chat") + "-" + (d || new Date()).toISOString().slice(0, 10) + ".pdf"; }
function fileTypeInfo(format) {
  const f = String(format || "").toLowerCase();
  return f === "xlsx" ? { cls: "xlsx", label: "XLSX", icon: "sheet" } : f === "pdf" ? { cls: "pdf", label: "PDF", icon: "doc" } : f === "csv" ? { cls: "csv", label: "CSV", icon: "table" } : { cls: "other", label: "FILE", icon: "doc" };
}
function normalizeFile(f) {
  if (!f || typeof f !== "object" || !f.id) return null;
  const rows = Number(f.rows);
  return { id: String(f.id).slice(0, 200), name: safeName(f.name || "report"), format: String(f.format || "").toLowerCase().slice(0, 8), rows: Number.isFinite(rows) && rows >= 0 ? rows : null, truncated: !!f.truncated };
}
function mergeFile(list, f) { const l = Array.isArray(list) ? list : []; if (f && !l.some((x) => x.id === f.id)) l.push(f); return l; }
function fileSub(f) {
  if (f.rows == null) return "";
  const n = f.rows.toLocaleString("en-IN");
  return f.truncated ? "First " + n + " row" + (f.rows === 1 ? "" : "s") + " only" : n + " row" + (f.rows === 1 ? "" : "s");
}
/* ==== files-helpers:end ==== */

function saveBlob(blob, name) {
  const url = URL.createObjectURL(blob), a = document.createElement("a");
  a.href = url; a.download = safeName(name); a.rel = "noopener"; a.style.display = "none"; document.body.append(a); a.click();
  setTimeout(() => { a.remove(); URL.revokeObjectURL(url); }, 1500);
}
function markExpired(card, msg) {
  card.classList.add("expired"); card.fbtn.disabled = true; card.fbtn.setAttribute("aria-disabled", "true");
  card.fnote.hidden = false; card.fnote.classList.add("err"); card.fnote.textContent = msg || EXPIRED_MSG;
}
function setFileLabel(btn, text) { btn.lab.textContent = text; }
async function downloadFile(f, card) {
  const btn = card.fbtn, note = card.fnote;
  if (btn.disabled) return;
  btn.disabled = true; btn.classList.add("busy"); btn.setAttribute("aria-busy", "true"); setFileLabel(btn, "Downloading…"); note.hidden = true; note.classList.remove("err");
  let label = "Download";
  try {
    const r = await fetch("/api/files/" + encodeURIComponent(f.id), { headers: { Authorization: "Bearer " + token } });
    if (!r.ok) {
      let msg = ""; try { const j = await r.json(); msg = String(j.detail || j.message || ""); } catch (e) { /* no body */ }
      if (r.status === 404 || r.status === 410) { f.expired = msg || EXPIRED_MSG; save(); markExpired(card, f.expired); return; }
      throw new Error(r.status === 401 ? "Your session has expired. Open AI Chat again from AutoRocket." : (msg || "Could not download the file (" + r.status + ")."));
    }
    const blob = await r.blob(); saveBlob(blob, nameFromDisposition(r.headers.get("Content-Disposition")) || f.name); label = "Downloaded";
  } catch (e) {
    note.hidden = false; note.classList.add("err"); note.textContent = e && e.message && !/Failed to fetch|NetworkError|Load failed/i.test(e.message) ? e.message : "Could not download the file. Check your connection and try again.";
  } finally {
    btn.classList.remove("busy"); btn.removeAttribute("aria-busy"); if (!card.classList.contains("expired")) btn.disabled = false;
    setFileLabel(btn, label); if (label === "Downloaded") setTimeout(() => setFileLabel(btn, "Download"), 2200);
  }
}
function fileCard(f) {
  const t = fileTypeInfo(f.format), card = el("div", "fcard fx-" + t.cls), tile = el("span", "ftile"), metaBox = el("div", "fmeta");
  tile.setAttribute("aria-hidden", "true"); tile.innerHTML = ic(t.icon, 22) + "<b>" + t.label + "</b>";
  const nm = el("b", "fname"); nm.textContent = f.name; nm.title = f.name; metaBox.append(nm);
  const sub = fileSub(f); if (sub) metaBox.append(el("span", "fsub", sub));
  if (f.format === "pdf" && f.truncated) metaBox.append(el("span", "fsub fwarn", "Ask for the Excel file to get every row"));
  const btn = el("button", "fbtn"); btn.type = "button"; btn.setAttribute("aria-label", "Download " + f.name); btn.innerHTML = ic("download", 18); btn.lab = el("span", null, "Download"); btn.append(btn.lab);
  const note = el("div", "fnote"); note.setAttribute("role", "status"); note.hidden = true;
  card.fbtn = btn; card.fnote = note; card.append(tile, metaBox, btn, note);
  btn.onclick = () => downloadFile(f, card);
  if (f.expired) markExpired(card, f.expired);
  return card;
}
function filesBlock(files) {
  const list = (files || []).filter((f) => f && f.id); if (!list.length) return null;
  const box = el("div", "fblock"); box.append(el("div", "fcap", "You can download the file" + (list.length > 1 ? "s" : "") + " you asked for here."));
  const cards = el("div", "fcards"); list.forEach((f) => cards.append(fileCard(f))); box.append(cards); return box;
}

/* ---------- PDF: the server renders a formatted PDF (the old print window is only the fallback) ---------- */
let pdfBusy = false;
function busyBtn(btn, on) {
  if (!btn) return; btn.disabled = !!on; btn.classList.toggle("busy", !!on); btn.setAttribute("aria-busy", String(!!on));
  if (btn.dataset.tip !== undefined) { if (on) { btn.dataset.tip0 = btn.dataset.tip; btn.dataset.tip = "Preparing PDF…"; btn.classList.add("show"); } else { if (btn.dataset.tip0) btn.dataset.tip = btn.dataset.tip0; btn.classList.remove("show"); } }
  else if (on) { btn.dataset.title0 = btn.title || ""; btn.title = "Preparing PDF…"; } else if (btn.dataset.title0 !== undefined) btn.title = btn.dataset.title0;
}
async function exportPdf(idxs, btn) {
  if (pdfBusy || !current) return;
  const a = agentOf(current.agent) || agentOf(agentKey) || { name: "AutoRocket AI" }, mi = multiInfo(meta), co = mi.multi ? mi.label : (company || "");
  const p = pdfPayload(current.messages, idxs, a.name, co, idxs.length === 1), akey = current.agent || agentKey;
  if (!p.items.length) { $("status").textContent = "Nothing to export yet."; return; }
  pdfBusy = true; busyBtn(btn, true); $("status").textContent = "";
  try {
    const r = await fetch("/api/export/pdf", { method: "POST", headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" }, body: JSON.stringify(p.body) });
    if (!r.ok) throw new Error("export " + r.status);
    const blob = await r.blob(), ct = r.headers.get("Content-Type") || blob.type || "";
    if (!blob.size || !/pdf/i.test(ct)) throw new Error("not a pdf");
    saveBlob(blob, nameFromDisposition(r.headers.get("Content-Disposition")) || pdfFallbackName(akey));
  } catch (e) {
    $("status").textContent = "Could not create the PDF on the server. Opening the print view instead."; openReport(idxs);
  } finally { pdfBusy = false; busyBtn(btn, false); }
}

/* ---------- PDF report (the browser's own print-to-PDF: works for every language, tables and charts) ---------- */
function reportBody(idx, canvases) {
  const m = current.messages[idx], sp = splitBlocks(m.content); let ci = 0, extra = "";
  sp.blocks.forEach((b) => {
    if (b.kind === "kpi" && Array.isArray(b.data)) extra += '<div class="kpis">' + b.data.slice(0, 6).map((k) => '<div class="kpi"><div class="l">' + esc(String(k.label ?? "")) + '</div><div class="v">' + esc(String(k.value ?? "")) + "</div>" + (k.delta ? '<div class="d">' + esc(String(k.delta)) + "</div>" : "") + "</div>").join("") + "</div>";
    else if (b.kind === "chart") { const cv = canvases[ci++]; if (cv) { try { extra += '<div class="ch"><img src="' + cv.toDataURL("image/png") + '"></div>'; } catch (e) { /* tainted or empty */ } } }
  });
  return extra + md(sp.text);
}
function openReport(idxs) {
  const a = agentOf(current && current.agent) || agentOf(agentKey) || { name: "AutoRocket AI" }, c = claims(), rows = $("messages").children;
  const now = new Date().toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" });
  let body = "";
  idxs.forEach((i) => {
    const m = current.messages[i]; if (!m || m.role !== "assistant" || !m.content) return;
    const q = i > 0 && current.messages[i - 1].role === "user" ? current.messages[i - 1] : null;
    const cvs = rows[i] ? Array.from(rows[i].querySelectorAll("canvas")) : [];
    body += '<section>' + (q ? '<div class="q"><b>Question</b><p>' + esc(q.content || "") + (q.files && q.files.length ? '<br><small>Attached: ' + esc(q.files.join(", ")) + "</small>" : "") + "</p></div>" : "") + '<div class="a">' + reportBody(i, cvs) + "</div></section>";
  });
  if (!body) { $("status").textContent = "Nothing to export yet."; return; }
  const title = "AutoRocket-" + a.name.replace(/\s+/g, "-") + "-" + new Date().toISOString().slice(0, 10);
  const css = "@page{size:A4;margin:16mm 14mm}*{box-sizing:border-box}body{font:13px/1.55 system-ui,Segoe UI,Roboto,Arial,sans-serif;color:#172033;margin:0}header{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:3px solid #1447e6;padding-bottom:10px;margin-bottom:14px}.brand{font-size:20px;font-weight:800;letter-spacing:.5px;color:#1447e6}.brand small{display:block;color:#667085;font-size:11px;font-weight:500;letter-spacing:0}.meta{font-size:11.5px;color:#475467;text-align:right}.meta b{color:#172033}section{margin:0 0 16px;break-inside:auto}.q{background:#eaf0ff;border-radius:8px;padding:8px 12px;margin-bottom:8px}.q p{margin:2px 0 0}.a h3,.a h4,.a h5{margin:12px 0 4px}table{border-collapse:collapse;width:100%;margin:8px 0;font-size:12px;break-inside:avoid}th,td{border:1px solid #d0d5dd;padding:5px 8px;text-align:left;vertical-align:top}th{background:#f2f4f7}tr:nth-child(even) td{background:#fafafa}p{margin:6px 0}ul,ol{margin:6px 0;padding-left:20px}code,pre{background:#f2f4f7;border-radius:4px;font-size:11.5px}pre{padding:8px;white-space:pre-wrap}.kpis{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0}.kpi{border:1px solid #d0d5dd;border-radius:8px;padding:6px 10px;min-width:110px}.kpi .l{font-size:11px;color:#667085}.kpi .v{font-size:16px;font-weight:700}.kpi .d{font-size:11px;color:#475467}.ch img{max-width:100%;max-height:300px;margin:8px 0}footer{margin-top:18px;border-top:1px solid #d0d5dd;padding-top:8px;font-size:10.5px;color:#667085}";
  const html = "<!doctype html><html><head><meta charset='utf-8'><title>" + esc(title) + "</title><style>" + css + "</style></head><body><header><div class='brand'>AUTOROCKET AI<small>" + esc(a.name) + " · Report</small></div><div class='meta'><div><b>" + esc(multiInfo(meta).multi ? multiInfo(meta).label : (company || "Company")) + "</b></div>" + (multiInfo(meta).multi && multiInfo(meta).names.length ? "<div><small>" + esc(multiInfo(meta).names.join(", ")) + "</small></div>" : "") + "<div>Prepared for " + esc(c.name || "user") + (meta.access ? " (" + esc(meta.access.tier_label) + ")" : "") + "</div><div>" + esc(now) + " IST</div></div></header>" + body + "<footer>Generated by AutoRocket AI from live AutoRocket data (read-only). Figures are as of the time above; verify important numbers on the AutoRocket screens named in each answer.</footer></body></html>";
  const w = window.open("", "_blank");
  if (!w) { $("status").textContent = "Please allow pop-ups for this site to download the PDF."; return; }
  w.document.open(); w.document.write(html); w.document.close();
  const go = () => { try { w.focus(); w.print(); } catch (e) { /* user can press Ctrl+P */ } };
  if (w.document.readyState === "complete") setTimeout(go, 400); else w.onload = () => setTimeout(go, 300);
}
function showAccess() {
  const a = meta.access; if (!a) return; const b = $("accBody"); b.textContent = "";
  const tier = el("div"); tier.append(el("span", "tier", a.tier_label)); b.append(tier);
  const mi = multiInfo(meta);
  if (mi.multi) { b.append(el("p", null, mi.label + ": answers cover every company of your organisation, one by one.")); if (mi.names.length) { const cl = el("ul"); mi.names.forEach((n) => cl.append(el("li", null, n))); b.append(cl); } }
  else b.append(el("p", null, "Company: " + (company || a.company || "this company") + ". " + a.scope));
  const ul = el("ul"); a.rules.forEach((r) => ul.append(el("li", null, r))); b.append(ul);
  b.append(el("p", null, a.agents + " agent" + (a.agents === 1 ? "" : "s") + " available to you. This assistant is read-only: it never changes or deletes anything."));
  $("accessBox").hidden = false;
}
function fitPlaceholder() { const t = $("input"); if (t) t.placeholder = window.innerWidth <= 560 ? "Ask anything…" : "Ask anything about your business data…"; }
function autosize() { const t = $("input"); t.style.height = "auto"; t.style.height = Math.min(t.scrollHeight, 140) + "px"; }

/* AutoRocket (parent window) tells us the user logged out: forget the token and the chats in memory. No network call, no redirect. */
function signOutLocal() {
  if (abortCtl) { try { abortCtl.abort(); } catch (e) { /* ignore */ } }
  try { sessionStorage.removeItem(TOKENKEY); sessionStorage.removeItem(KEYSTORE); } catch (e) { /* ignore */ }
  token = ""; company = ""; meta = {}; convs = []; current = null; agents = []; agentKey = null; pending = []; loadedFor = null; busy = false;
  clearUser(); $("orgPill").hidden = true; $("modelTag").textContent = "Signed out"; setBusy(false); renderChips();
  renderAgentNav(); renderHome(); route();
  const sub = $("subtitle"); if (!sub.dataset.orig) sub.dataset.orig = sub.textContent;
  sub.textContent = "You have been signed out. Open AI Chat again from AutoRocket."; sub.hidden = false;
  $("status").textContent = sub.textContent; showSignin(sub.textContent);
}
window.addEventListener("message", (e) => {
  if (!e.data || e.data.type !== "autorocket:logout") return;
  if (e.source !== window.parent && e.source !== window.opener) return;
  signOutLocal();
});

window.addEventListener("message", (e) => {
  if (!e.data || e.data.type !== "autorocket:theme" || (e.data.theme !== "dark" && e.data.theme !== "light")) return;
  if (e.source !== window.parent && e.source !== window.opener) return;
  setTheme(e.data.theme, false);
});

document.addEventListener("DOMContentLoaded", () => {
  $("collapseBtn").innerHTML = ic("chevl", 20); $("sideClose").innerHTML = ic("x", 22); $("menuBtn").innerHTML = ic("menu", 22);
  document.querySelector("#newBtn .ni").innerHTML = ic("plus", 20); document.querySelector(".dsearch .si").innerHTML = ic("search", 18);
  $("attachBtn").innerHTML = ic("attach", 22); $("sendBtn").innerHTML = ic("send", 22); $("stopBtn").innerHTML = ic("stop", 20); document.querySelector("#pdfChatBtn .pi").innerHTML = ic("doc", 18);
  document.querySelector("#orgPill .ico").innerHTML = ic("build", 16); fitPlaceholder(); window.addEventListener("resize", fitPlaceholder); micUi("idle"); setTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light", false);
  $("themeBtn").onclick = () => setTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark", true);
  try { if (localStorage.getItem("ar_side") === "1") { $("app").classList.add("side-collapsed"); $("collapseBtn").innerHTML = ic("chevr", 20); $("collapseBtn").setAttribute("aria-expanded", "false"); $("collapseBtn").setAttribute("aria-label", "Expand sidebar"); } } catch (e) { /* ignore */ }
  $("collapseBtn").onclick = () => { const on = $("app").classList.toggle("side-collapsed"); $("collapseBtn").innerHTML = ic(on ? "chevr" : "chevl", 20); $("collapseBtn").setAttribute("aria-expanded", String(!on)); $("collapseBtn").setAttribute("aria-label", on ? "Expand sidebar" : "Collapse sidebar"); try { localStorage.setItem("ar_side", on ? "1" : "0"); } catch (e) { /* ignore */ } };
  $("sideClose").onclick = () => { closeNav(); $("menuBtn").focus(); };
  $("newBtn").onclick = newChat;
  $("menuBtn").onclick = () => { const on = $("sidebar").classList.toggle("open"); $("backdrop").classList.toggle("on", on); if (on) setTimeout(() => { const f = document.querySelector('.arow[aria-current="true"]') || $("newBtn"); if (f) f.focus(); }, 60); };
  $("backdrop").onclick = closeNav;
  window.addEventListener("hashchange", () => { if (token) route(); });
  $("search").oninput = renderConvs;
  $("composer").onsubmit = (e) => { e.preventDefault(); send().catch((er) => { $("status").textContent = er.message; setBusy(false); }); };
  $("stopBtn").onclick = () => { if (abortCtl) abortCtl.abort(); };
  $("attachBtn").onclick = () => $("fileIn").click();
  $("fileIn").onchange = (e) => { addFiles(e.target.files); e.target.value = ""; };
  $("micBtn").onclick = () => { toggleMic().catch((e) => { $("status").textContent = e.message; rec = null; micUi("idle"); }); };
  $("pdfChatBtn").onclick = () => { if (!current) { $("status").textContent = "Nothing to export yet."; return; } exportPdf(current.messages.map((m, i) => i).filter((i) => current.messages[i].role === "assistant" && !current.messages[i].error), $("pdfChatBtn")); };
  $("who").onclick = showAccess; $("accClose").onclick = () => { $("accessBox").hidden = true; }; $("accessBox").onclick = (e) => { if (e.target === $("accessBox")) $("accessBox").hidden = true; };
  const comp = $("composer");
  ["dragenter", "dragover"].forEach((ev) => comp.addEventListener(ev, (e) => { e.preventDefault(); comp.classList.add("drag"); }));
  ["dragleave", "drop"].forEach((ev) => comp.addEventListener(ev, (e) => { e.preventDefault(); comp.classList.remove("drag"); }));
  comp.addEventListener("drop", (e) => { if (e.dataTransfer && e.dataTransfer.files.length) addFiles(e.dataTransfer.files); });
  $("input").addEventListener("paste", (e) => { const fs = Array.from((e.clipboardData && e.clipboardData.files) || []); if (fs.length) { e.preventDefault(); addFiles(fs); } });
  $("input").oninput = autosize;
  $("input").onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("composer").requestSubmit(); } };
  $("keyBtn").onclick = () => { const v = $("keyIn").value.trim(); if (!v) return; try { sessionStorage.setItem(KEYSTORE, v); } catch (e) { /* ignore */ } $("keyErr").textContent = ""; boot(); };
  $("keyIn").onkeydown = (e) => { if (e.key === "Enter") $("keyBtn").click(); };
  boot();
});
