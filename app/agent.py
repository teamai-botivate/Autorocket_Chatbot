"""Claude tool loop: search_schema / describe_tables / run_sql. Streams events to the caller."""
from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import json
import re
import time
from decimal import Decimal
from collections.abc import AsyncIterator
from functools import lru_cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from anthropic import AsyncAnthropic

from . import agents as agents_mod
from . import appapi
from . import attach as attach_mod
from . import guide as guide_mod
from .config import ROOT, get_settings
from .db import run_read_only
from .guard import GuardError, guard
from .kb import catalog_for
from .policy import Principal

TOOLS: list[dict[str, Any]] = [
    {
        "name": "search_schema",
        "description": "Find which tables hold the data for a topic. Give business keywords (e.g. 'pending purchase order vendor'). Returns up to 8 table names with their meaning.",
        "input_schema": {"type": "object", "properties": {"query": {"type": "string", "maxLength": 200}}, "required": ["query"]},
    },
    {
        "name": "describe_tables",
        "description": "Get exact columns (with meanings, enum values), rules and join keys for up to 6 tables. Call this before writing SQL for a table you have not described yet.",
        "input_schema": {"type": "object", "properties": {"tables": {"type": "array", "items": {"type": "string"}, "maxItems": 6}}, "required": ["tables"]},
    },
    {
        "name": "run_sql",
        "description": "Run ONE read-only PostgreSQL SELECT (or WITH ... SELECT) against the company's data. Company filter and row cap are added automatically. Double-quote all identifiers.",
        "input_schema": {
            "type": "object",
            "properties": {
                "sql": {"type": "string", "maxLength": 8000},
                "purpose": {"type": "string", "maxLength": 80, "description": "Short human label, e.g. 'Count pending purchase orders'"},
            },
            "required": ["sql", "purpose"],
        },
    },
    {
        "name": "export_report",
        "description": (
            "Create a real downloadable file (PDF, Excel .xlsx or CSV) that you AUTHOR for the user. Use it whenever the user asks for a report, export, file, download, PDF, Excel or CSV. "
            "First gather and verify the facts with run_sql / app_api; then call this ONCE. You write the title, summary, key figures and observations (only numbers you verified); "
            "every table comes straight from the SQL you give per section, with ALL rows (up to the export limit), so the file is complete and exact. Company filter and row cap are added automatically. "
            "CSV holds one table only (the first sql section). The file is shown to the user as a download card under your answer."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "format": {"type": "string", "enum": ["pdf", "xlsx", "csv"]},
                "title": {"type": "string", "maxLength": 120},
                "subtitle": {"type": "string", "maxLength": 200},
                "summary": {"type": "string", "maxLength": 4000, "description": "Executive summary in markdown (verified numbers only)"},
                "kpis": {
                    "type": "array", "maxItems": 8,
                    "items": {"type": "object", "properties": {"label": {"type": "string"}, "value": {"type": "string"}, "note": {"type": "string"}}, "required": ["label", "value"]},
                },
                "sections": {
                    "type": "array", "maxItems": 8,
                    "items": {
                        "type": "object",
                        "properties": {
                            "heading": {"type": "string", "maxLength": 120},
                            "text": {"type": "string", "maxLength": 6000, "description": "Markdown: findings or observations for this section"},
                            "sql": {"type": "string", "maxLength": 8000, "description": "ONE read-only SELECT whose result becomes this section's table"},
                            "table_note": {"type": "string", "maxLength": 300},
                        },
                        "required": ["heading"],
                    },
                },
                "basis": {"type": "string", "maxLength": 1500, "description": "How the figures were counted (the screen/rule they follow)"},
                "purpose": {"type": "string", "maxLength": 80, "description": "Short human label, e.g. 'Create overdue tasks Excel'"},
            },
            "required": ["format", "title", "sections", "purpose"],
        },
    },
]

APP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "describe_app_api",
        "description": "Get the exact rules, parameters and response fields of up to 4 AutoRocket screen endpoints (from the screens catalog) before calling them.",
        "input_schema": {"type": "object", "properties": {"endpoints": {"type": "array", "items": {"type": "string"}, "maxItems": 4}}, "required": ["endpoints"]},
    },
    {
        "name": "app_api",
        "description": "Read the SAME numbers AutoRocket shows on its own screens (dashboards, cards, lists) by calling the app's read-only API. Use this first for any question that matches a screen in the catalog, so the answer equals what the user sees in AutoRocket.",
        "input_schema": {
            "type": "object",
            "properties": {
                "endpoint": {"type": "string", "description": "key from the screens catalog"},
                "params": {"type": "object", "description": "query parameters declared for that endpoint (e.g. date as dd-mm-yyyy or yyyy-mm-dd exactly as described)"},
                "path_params": {"type": "object", "description": "values for {name} placeholders in the endpoint path (e.g. the Tally company id), if the endpoint has any"},
                "purpose": {"type": "string", "maxLength": 80},
            },
            "required": ["endpoint", "purpose"],
        },
    },
]

_client: AsyncAnthropic | None = None


def client() -> AsyncAnthropic:
    global _client
    if _client is None:
        _client = AsyncAnthropic(api_key=get_settings().anthropic_api_key, max_retries=2, timeout=120)
    return _client


@lru_cache
def _system_text() -> str:
    return (Path(ROOT) / "prompts" / "system.md").read_text(encoding="utf-8")


@lru_cache
def _guide_prompt() -> str:
    return (Path(ROOT) / "prompts" / "implementer.md").read_text(encoding="utf-8")


def _agent_catalog(p: Principal, ag: "agents_mod.AgentDef | None"):
    """Tables this agent may use for THIS role. Some agents (Accountant) allow SQL only for certain roles."""
    if ag and ag.sql_roles is not None and p.role.upper() not in ag.sql_roles:
        return catalog_for(p).restrict(set())
    return catalog_for(p).restrict(ag.tables if ag else None)


def system_blocks(p: Principal, ag: "agents_mod.AgentDef | None" = None, with_screens: bool = False, question: str = "", history_text: str = "") -> list[dict[str, Any]]:
    no_tools = bool(ag and not ag.use_tools)
    cat = _agent_catalog(p, ag) if not no_tools else None
    static = _guide_prompt() if no_tools else _system_text()
    if ag:
        static += f"\n\n# You are {ag.name}\n{ag.persona}\nStay within your domain; for questions that belong to another AutoRocket agent say so briefly and answer what you can from your own data."
        if ag.routing:
            static += f"\n{ag.routing}"
        kt = agents_mod.kpi_text(ag) if not no_tools else ""
        if kt:
            static += "\n\n# Your KPIs and how AutoRocket computes them (use these exact rules so numbers match the screens)\n" + kt
    if with_screens and appapi.registry():
        static += "\n\n# AutoRocket screens catalog (use app_api; same numbers as the app's screens)\n" + appapi.catalog_text(ag.endpoints if ag else None)
    if cat is not None:
        static += "\n\n# Tables you can use (name — meaning). Use describe_tables for columns.\n" + cat.index_text()
    now = dt.datetime.now(ZoneInfo("Asia/Kolkata"))
    company = p.company or "the user's company"
    dynamic = (
        f"Today is {now:%A, %d %B %Y}, {now:%H:%M} India time (IST). "
        f"Signed-in user: {p.name or 'user'} (role: {p.role.lower()}, access level: {p.tier}). Company: {company}."
    )
    if p.multi_company and not no_tools:  # organisation view: only the dynamic block changes, the cached static block stays identical
        names = ", ".join(n for _, n in p.companies)
        dynamic += (
            f"\n\n# ORGANISATION VIEW (All Companies, {len(p.companies)} companies: {names})\n"
            "- The user chose All Companies in AutoRocket: every answer must cover all these companies.\n"
            "- SQL results arrive company by company (the same query was run for each). Present the answer company by company with the company name as the heading; never mix companies.\n"
            "- Give ONE grand total across companies only when the tool result contains an 'ALL COMPANIES TOTAL (computed by the system)' block. Never compute totals yourself, except per-group sums when the user asks for them, and then say they are your own sums.\n"
            "- Name every company that has no records or could not be read; do not skip it.\n"
            "- Screen (app_api) data is merged by AutoRocket across the companies: present it per company too, using the company field when the data has one.\n"
            "- Tally books are not available in this view (one company at a time)."
        )
    if ag and ag.knowledge:  # routed knowledge goes in the non-cached block so the cached static block stays identical
        files = guide_mod.route_topics(question, history_text)
        dynamic += ("\n\nYou have no data tools; answer from the knowledge base only.\n\n# KNOWLEDGE BASE (topics: " + guide_mod.topic_label(files) + ")\n" + guide_mod.knowledge_text(files))
    return [{"type": "text", "text": static, "cache_control": {"type": "ephemeral"}}, {"type": "text", "text": dynamic}]


def _compact_rows(res: dict, limit_chars: int = 18000) -> str:
    """Rows as a compact JSON for the model; trimmed to a char budget."""
    cols, rows = res["columns"], res["rows"]
    out, used = [], 0
    for r in rows:
        s = json.dumps(r, ensure_ascii=False, separators=(",", ":"), default=str)
        if used + len(s) > limit_chars:
            break
        out.append(s)
        used += len(s) + 1
    note = ""
    if len(out) < len(rows):
        note = f" (showing first {len(out)} of {len(rows)} fetched rows)"
    if res["truncated"]:
        note += " (more rows exist beyond the row cap)"
    return f"columns={json.dumps(cols)} row_count={res['row_count']}{note}\nrows=[" + ",".join(out) + "]"


def friendly_db_error(e: Exception) -> str:
    m = str(e).split("\n")[0]
    low = m.lower()
    if "statement timeout" in low or "canceling statement" in low:
        return "The query took too long. Make it simpler (fewer joins, narrower date range, aggregate in SQL)."
    # column/relation/syntax errors are useful for the model to self-correct; they never contain data.
    return m[:300]


_RATIO_RE = re.compile(r"(avg|average|pct|percent|rate|ratio|per_)", re.I)
MULTI_SQL_CONCURRENCY = 4
MULTI_CHAR_BUDGET = 18000


def _num(v: Any) -> bool:
    return isinstance(v, (int, float, Decimal)) and not isinstance(v, bool)


def _fmt_total(d: Decimal) -> Any:
    return int(d) if d == d.to_integral_value() else float(round(d, 4))


def _multi_total(cols: list[str], one_rows: list[list]) -> str:
    """Column-wise sum over the companies' single rows (Decimal-safe). Ratio-like columns and non-numeric columns show '-'."""
    parts = []
    for i, c in enumerate(cols):
        vals = [r[i] for r in one_rows]
        nums = [v for v in vals if _num(v)]
        if _RATIO_RE.search(c) or not nums or any(v is not None and not _num(v) for v in vals):
            parts.append(f"{c}: -")
        else:
            parts.append(f"{c}: {_fmt_total(sum((Decimal(str(v)) for v in nums), Decimal(0)))}")
    return "; ".join(parts)


async def _run_sql_multi(p: Principal, sql: str, cat, trace: dict, s) -> tuple[str, bool]:
    """Organisation view: the SAME query once per company (each company's id as the tenant), never across companies."""
    gs = [(cid, name, guard(sql, cat, cid, s.max_rows, p.tally_company_ids, False)) for cid, name in p.companies]  # GuardError = same for all
    trace["sql"] = gs[0][2].original
    trace["tables"] = gs[0][2].tables
    sem = asyncio.Semaphore(MULTI_SQL_CONCURRENCY)

    async def one(g):
        async with sem:
            try:
                return await run_read_only(g.sql, s.max_rows, s.statement_timeout_ms), None
            except Exception as e:  # noqa: BLE001
                return None, e

    results = await asyncio.gather(*[one(g) for _, _, g in gs])
    n = len(gs)
    ok = [(name, r) for (cid, name, _), (r, e) in zip(gs, results) if e is None]
    trace["companies"] = n
    if not ok:
        msg = friendly_db_error(results[0][1])
        trace["error"] = msg[:200]
        return f"Database error: {msg}", True
    budget = max(MULTI_CHAR_BUDGET // n, 1500)
    out = [f"ORGANISATION VIEW: the same query was run separately for each of the {n} companies below. Present the answer company by company (company name as heading); never mix companies."]
    for (cid, name, _), (r, e) in zip(gs, results):
        out.append(f"\n=== Company: {name} ===")
        if e is not None:
            out.append("Could not read this company's data right now.")
        elif not r["rows"]:
            out.append("No records for this company.")
        else:
            out.append(_compact_rows(r, budget))
    trace["rows"] = sum(r["row_count"] for _, r in ok)
    first = next((r for _, r in ok if r["rows"]), None)
    trace["sample"] = json.dumps(first["rows"][:5], ensure_ascii=False, default=str)[:700] if first else "[]"
    if len(ok) == len(results) and all(r["row_count"] == 1 and not r["truncated"] for _, r in ok) and len({tuple(r["columns"]) for _, r in ok}) == 1:
        out.append("\n=== ALL COMPANIES TOTAL (computed by the system) ===")
        out.append(_multi_total(ok[0][1]["columns"], [r["rows"][0] for _, r in ok]))
        out.append("('-' = not a number, or a ratio/average that cannot be added up.)")
    else:
        out.append("\nNo combined total is provided for this result (it has several rows per company, or a company is missing). Add per-group sums across companies only if the user asks, and say they are your own sums.")
    return "\n".join(out), False


def _parse_export(args: dict) -> dict:
    """Validate an export_report call (document schema v2; the old v1 {format,title,sql} is one section). Raises ValueError with a message the model can act on."""
    fmt = str(args.get("format", "")).lower().strip()
    if fmt not in ("pdf", "xlsx", "csv"):
        raise ValueError('format must be "pdf", "xlsx" or "csv".')
    title = str(args.get("title") or "").strip()[:120]
    if not title:
        raise ValueError("title is required.")
    raw = args.get("sections")
    if raw is None and args.get("sql"):  # v1: a single table
        raw = [{"heading": title, "sql": args.get("sql")}]
    if not isinstance(raw, list) or not raw:
        raise ValueError("sections is required: a list of up to 8 sections, each with a heading and a sql and/or text.")
    if len(raw) > 8:
        raise ValueError("at most 8 sections are allowed; merge some.")
    sections = []
    for x in raw:
        if not isinstance(x, dict):
            raise ValueError("each section must be an object with heading, text and/or sql.")
        sec = {"heading": str(x.get("heading") or "").strip()[:120], "text": str(x.get("text") or "")[:6000], "sql": str(x.get("sql") or "").strip()[:8000], "note": str(x.get("table_note") or "")[:300]}
        if sec["sql"] or sec["text"].strip():
            sections.append(sec)
    if not sections:
        raise ValueError("at least one section needs a sql or a text.")
    if fmt == "csv" and not any(x["sql"] for x in sections):
        raise ValueError("a CSV needs at least one section with a sql (CSV holds the first table only).")
    kraw = args.get("kpis") or []
    if not isinstance(kraw, list) or len(kraw) > 8 or any(not isinstance(k, dict) or not str(k.get("label", "")).strip() or k.get("value") in (None, "") for k in kraw):
        raise ValueError("kpis must be a list of at most 8 objects, each with label and value.")
    kpis = [{"label": str(k["label"])[:60], "value": str(k["value"])[:40], "note": str(k.get("note") or "")[:80]} for k in kraw]
    return {"format": fmt, "title": title, "subtitle": str(args.get("subtitle") or "")[:200], "summary": str(args.get("summary") or "")[:4000],
            "kpis": kpis, "sections": sections, "basis": str(args.get("basis") or "")[:1500]}


async def _export_table(p: Principal, sql: str, cat, s, cap: int, timeout: int):
    """One section's table: the same guard as run_sql (cap = export limit); in the organisation view once per company with a first column "Company"."""
    from . import reports as R

    tally_ok = p.tally_pages is not None and not p.multi_company
    if not p.multi_company:
        g = guard(sql, cat, p.tenant_id, cap, p.tally_company_ids, tally_ok)
        res = await run_read_only(g.sql, cap, timeout)
        return g, R.Table(res["columns"], res["rows"], len(res["rows"]), bool(res["truncated"]))
    gs = [(cid, name, guard(sql, cat, cid, cap, p.tally_company_ids, False)) for cid, name in p.companies]
    sem = asyncio.Semaphore(MULTI_SQL_CONCURRENCY)

    async def one(g):
        async with sem:
            return await run_read_only(g.sql, cap, timeout)

    results = await asyncio.gather(*[one(g) for _, _, g in gs])
    cols = ["Company"] + list(results[0]["columns"])
    rows: list[list] = []
    trunc = any(r["truncated"] for r in results)
    for (_, name, _), r in zip(gs, results):
        rows.extend([name] + list(row) for row in r["rows"])
    if len(rows) > cap:
        rows, trunc = rows[:cap], True
    return gs[0][2], R.Table(cols, rows, len(rows), trunc)


async def _export_report(p: Principal, args: dict, cat, trace: dict, s) -> tuple[str, bool]:
    from . import reports as R

    try:
        spec = _parse_export(args)
    except ValueError as e:
        trace["error"] = str(e)[:200]
        return f"Invalid export request: {e}", True
    cap = max(1, s.export_max_rows)
    timeout = max(30000, s.statement_timeout_ms)
    sections: list[R.Section] = []
    first_sql, tables = "", []
    tally_ok = p.tally_pages is not None and not p.multi_company
    for sec in spec["sections"]:  # check EVERY section's SQL first: nothing runs when any of them is blocked / invalid
        if sec["sql"]:
            guard(sec["sql"], cat, p.companies[0][0] if p.multi_company else p.tenant_id, cap, p.tally_company_ids, tally_ok)
    for sec in spec["sections"]:  # any blocked / invalid SQL fails the WHOLE call (GuardError -> is_error) so the model can fix it
        tbl = None
        if sec["sql"]:
            g, tbl = await _export_table(p, sec["sql"], cat, s, cap, timeout)
            tbl.note = sec["note"]
            first_sql = first_sql or g.original
            tables += [t for t in g.tables if t not in tables]
        sections.append(R.Section(sec["heading"] or (f"Table {len(sections) + 1}" if tbl else "Details"), sec["text"], tbl))
    company = f"All Companies ({len(p.companies)})" if p.multi_company else (p.company or "")
    doc = R.Doc(spec["title"], spec["subtitle"], company, spec["summary"], spec["kpis"], sections, spec["basis"])
    data, ctype, ext = await asyncio.to_thread(R.build_file, doc, spec["format"])
    fname = R.file_name(spec["title"], ext)
    f = R.STORE.put(p.user_id, p.tenant_id, fname, ctype, data)
    tbls = [(sc, sc.table) for sc in sections if sc.table is not None]
    rows = sum(t.total_rows for _, t in tbls)
    trunc = any(t.truncated for _, t in tbls)
    trace["sql"], trace["tables"], trace["rows"] = first_sql, tables, rows
    trace["file"] = {"id": f.id, "name": fname, "format": ext, "rows": rows, "truncated": trunc}
    trace["sample"] = f"exported {fname}"
    out = [f"FILE CREATED: {fname} ({spec['format'].upper()}, {len(data) // 1024} KB). It is attached under your answer as a download card; the user can download it there."]
    for sc, t in tbls:
        line = f'- Table "{sc.heading}": {t.total_rows:,} rows{" (row limit reached: more rows exist)" if t.truncated else ""}; columns: {", ".join(map(str, t.columns))}'
        out.append(line)
        if t.rows:
            out.append("  first rows: " + json.dumps(t.rows[:5], ensure_ascii=False, default=str)[:600])
    if spec["format"] == "csv" and len(tbls) > 1:
        out.append("NOTE: a CSV holds only ONE table (the first sql section); tell the user, and offer Excel for all sections.")
    out.append("Do NOT paste the rows or a link. Reply in 2-4 short lines: what the file contains, the key verified figures, and that it can be downloaded below.")
    return "\n".join(out), False


async def _exec_tool(p: Principal, name: str, args: dict, trace: dict, access: str = "", ag: "agents_mod.AgentDef | None" = None) -> tuple[str, bool]:
    s = get_settings()
    cat = _agent_catalog(p, ag)
    try:
        if name == "export_report":
            return await _export_report(p, args, cat, trace, s)
        if name == "search_schema":
            hits = cat.search(str(args.get("query", "")))
            if not hits:
                return "No matching tables. Try different business words, or the data may not exist.", False
            return "\n".join(f"{t.name} — {t.description[:160]}" for t in hits), False
        if name == "describe_tables":
            tbls = [str(x) for x in (args.get("tables") or [])][:6]
            trace["tables"] = [t for t in tbls]
            return cat.describe(tbls), False
        if name == "describe_app_api":
            return appapi.describe([str(x) for x in (args.get("endpoints") or [])], ag.endpoints if ag else None), False
        if name == "app_api":
            key = str(args.get("endpoint", ""))
            text, path = await appapi.call(key, args.get("params") or {}, access, ag.endpoints if ag else None, args.get("path_params") or {}, p.multi_company)
            trace["source"] = path
            trace["params"] = {k: str(v)[:60] for k, v in list((args.get("params") or {}).items())[:8]}
            trace["sample"] = text[:600]
            return text, False
        if name == "run_sql" and p.multi_company:
            return await _run_sql_multi(p, str(args.get("sql", "")), cat, trace, s)
        if name == "run_sql":
            g = guard(str(args.get("sql", "")), cat, p.tenant_id, s.max_rows, p.tally_company_ids, p.tally_pages is not None and not p.multi_company)
            trace["sql"] = g.original
            trace["tables"] = g.tables
            res = await run_read_only(g.sql, s.max_rows, s.statement_timeout_ms)
            trace["rows"] = res["row_count"]
            trace["sample"] = json.dumps(res["rows"][:5], ensure_ascii=False, default=str)[:700]
            return _compact_rows(res), False
        return f"Unknown tool {name}", True
    except appapi.AppApiError as e:
        trace["error"] = str(e)[:200]
        return f"Screen API: {e}", True
    except GuardError as e:
        trace["error"] = str(e)[:200]
        return f"Not allowed / invalid: {e}", True
    except Exception as e:  # DB error: give the model the (data-free) message so it can fix the SQL
        msg = friendly_db_error(e)
        trace["error"] = msg[:200]
        return f"Database error: {msg}", True


def _mark_cache(msgs: list[dict]) -> None:
    """Rolling cache breakpoint on the last block so later tool steps reuse the earlier steps' tokens."""
    for m in msgs:
        if isinstance(m["content"], list):
            for b in m["content"]:
                b.pop("cache_control", None)
    last = msgs[-1]
    if isinstance(last["content"], list) and last["content"]:
        last["content"][-1]["cache_control"] = {"type": "ephemeral"}


def _history_to_messages(history: list[dict]) -> list[dict]:
    msgs: list[dict] = []
    for h in history[-20:]:
        role = "assistant" if h.get("role") == "assistant" else "user"
        text = str(h.get("content") or "")[:8000]
        if role == "assistant" and h.get("memory"):
            text += "\n\n[Earlier lookups behind this answer — for your reference]\n" + str(h["memory"])[:3000]
        if not text.strip():
            continue
        if msgs and msgs[-1]["role"] == role:
            msgs[-1]["content"] += "\n\n" + text
        else:
            msgs.append({"role": role, "content": text})
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    return msgs


def _memory_digest(traces: list[dict]) -> str:
    parts = []
    for t in traces:
        if t.get("error"):
            continue
        if t.get("name") == "app_api":
            parts.append(f"- {t.get('label','')}: screen API {t.get('source')} params={t.get('params')} | result={t.get('sample','')[:350]}")
            continue
        if t.get("name") == "export_report" and t.get("file"):
            f = t["file"]
            parts.append(f"- exported file {f['name']} ({f['rows']} rows; the file may have expired) | SQL: {str(t.get('sql',''))[:400]}")
            continue
        if t.get("name") != "run_sql":
            continue
        parts.append(f"- {t.get('label','')}: SQL: {str(t.get('sql',''))[:500]} | rows={t.get('rows')} | sample={t.get('sample','')[:300]}")
    return "\n".join(parts)[:2800]


_tenant_clients: dict[tuple[str, int], Any] = {}


def client_for(tk) -> Any:
    """The AI client for one company's own key (Claude -> Anthropic SDK, OpenAI -> adapter with the same streaming interface)."""
    k = (tk.provider, hashlib.sha256(tk.key.encode()).hexdigest())
    c = _tenant_clients.get(k)
    if c is None:
        if len(_tenant_clients) > 200:
            _tenant_clients.clear()
        if tk.provider == "openai":
            from .llm_openai import make_openai_client
            c = make_openai_client(tk.key)
        else:
            c = AsyncAnthropic(api_key=tk.key, max_retries=2, timeout=120)
        _tenant_clients[k] = c
    return c


async def run_turn(p: Principal, history: list[dict], message: str, access_token: str = "", agent_key: str = "super", attachments: "list[dict] | None" = None, llm: Any = None, model: "str | None" = None, own_key: bool = False) -> AsyncIterator[dict]:
    """Yields events: text, tool_start, tool_end, done, error."""
    s = get_settings()
    t0 = time.perf_counter()
    msgs = _history_to_messages(history)
    if attachments:  # files of THIS question only (never kept); the model gets them as untrusted data
        try:
            blocks, fnames = await asyncio.to_thread(attach_mod.to_blocks, attachments, message)
        except attach_mod.AttachError as e:
            yield {"type": "error", "message": str(e)}
            return
        if msgs and msgs[-1]["role"] == "user":
            prev = msgs.pop()["content"]
            blocks.insert(0, {"type": "text", "text": prev})
        msgs.append({"role": "user", "content": blocks})
    elif msgs and msgs[-1]["role"] == "user":
        msgs[-1]["content"] += "\n\n" + message
    else:
        msgs.append({"role": "user", "content": message})
    ag = agents_mod.get_agent(agent_key) or agents_mod.get_agent("super")
    use_tools = ag is None or ag.use_tools
    use_screens = use_tools and bool(access_token) and bool(appapi.registry()) and (ag is None or ag.endpoints is None or bool(ag.endpoints))
    tools = (TOOLS + (APP_TOOLS if use_screens else [])) if use_tools else []
    recent_user = " ".join(str(h.get("content") or "")[:600] for h in history if h.get("role") != "assistant")[-1800:] if not use_tools else ""
    system = system_blocks(p, ag, use_screens, message, recent_user)
    usage = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    traces: list[dict] = []
    answer_parts: list[str] = []
    first_token_ms: int | None = None
    steps = 0
    consulted: dict[str, dict] = {}
    files: list[dict] = []
    try:
        for step in range(s.max_tool_steps):
            last = step == s.max_tool_steps - 1
            kwargs: dict[str, Any] = dict(model=model or s.model, max_tokens=s.max_tokens, system=system, messages=msgs)
            if tools:
                kwargs["tools"] = tools
            if last and tools:
                kwargs["tool_choice"] = {"type": "none"}
            _mark_cache(msgs)
            step_text = ""
            async with (llm or client()).messages.stream(**kwargs) as stream:
                async for ev in stream:
                    if ev.type == "content_block_delta" and getattr(ev.delta, "type", "") == "text_delta":
                        if first_token_ms is None:
                            first_token_ms = int((time.perf_counter() - t0) * 1000)
                        if not step_text and answer_parts:  # separate text of different steps, same as the final join
                            yield {"type": "text", "text": "\n\n"}
                        step_text += ev.delta.text
                        yield {"type": "text", "text": ev.delta.text}
                    elif ev.type == "content_block_start" and getattr(ev.content_block, "type", "") == "tool_use":
                        yield {"type": "tool_start", "id": ev.content_block.id, "name": ev.content_block.name}
                final = await stream.get_final_message()
            u = final.usage
            usage["input"] += u.input_tokens or 0
            usage["output"] += u.output_tokens or 0
            usage["cache_read"] += getattr(u, "cache_read_input_tokens", 0) or 0
            usage["cache_write"] += getattr(u, "cache_creation_input_tokens", 0) or 0
            if step_text.strip():
                answer_parts.append(step_text)
            steps += 1
            if final.stop_reason != "tool_use":
                break
            msgs.append({"role": "assistant", "content": [b.model_dump(exclude_none=True) for b in final.content]})
            uses = [b for b in final.content if b.type == "tool_use"]
            if ag and ag.key == "super":  # tell the user WHICH department agents the Super Agent is asking (shown in the typing stage line)
                for b in uses:
                    owners = agents_mod.consulted_agents(b.name, b.input or {})
                    if owners:
                        consulted.update({a.key: {"key": a.key, "name": a.name, "icon": a.icon, "color": a.color} for a in owners})
                        yield {"type": "consulting", "id": b.id, "agents": [{"key": a.key, "name": a.name, "icon": a.icon, "color": a.color} for a in owners], "purpose": str((b.input or {}).get("purpose") or "")[:120]}

            async def one(b):
                tr: dict = {"id": b.id, "name": b.name, "label": str((b.input or {}).get("purpose") or ""), "ok": True}
                t1 = time.perf_counter()
                text, is_err = await _exec_tool(p, b.name, b.input or {}, tr, access_token, ag)
                tr["ms"] = int((time.perf_counter() - t1) * 1000)
                tr["ok"] = not is_err
                return tr, {"type": "tool_result", "tool_use_id": b.id, "content": text, **({"is_error": True} if is_err else {})}

            results = await asyncio.gather(*[one(b) for b in uses])
            for tr, _ in results:
                traces.append(tr)
                yield {"type": "tool_end", "id": tr["id"], "ok": tr["ok"], "ms": tr["ms"], "label": tr["label"], "name": tr["name"]}
                if tr.get("file") and tr["ok"]:
                    files.append(tr["file"])
                    yield {"type": "file", **tr["file"]}
            msgs.append({"role": "user", "content": [r for _, r in results]})
        answer = "\n\n".join(answer_parts).strip() or (
            "I can't help with that request. This assistant is read-only and never shows passwords, login tokens or other people's credentials, "
            "and it can't change or delete anything. Ask me about your business data instead."
            if getattr(final, "stop_reason", "") == "refusal"
            else "I could not produce an answer. Please try rephrasing."
        )
        public_trace = []
        for t in traces:
            item = {"name": t["name"], "label": t.get("label", ""), "ok": t["ok"], "ms": t["ms"], "tables": t.get("tables", []), "rows": t.get("rows")}
            if t.get("source"):
                item["source"] = t["source"]
            if t.get("sql") and p.is_admin:  # SQL text only for admins; never result rows
                item["sql"] = t["sql"]
            public_trace.append(item)
        yield {
            "type": "done",
            "content": answer,
            "trace": public_trace,
            "memory": _memory_digest(traces),
            "meta": {
                "model": model or s.model, "agent": ag.key if ag else "", "steps": steps, "usage": usage,
                "first_token_ms": first_token_ms, "total_ms": int((time.perf_counter() - t0) * 1000),
                "consulted": list(consulted.values()),
                "files": files,
            },
        }
    except Exception as e:  # noqa: BLE001
        yield {"type": "error", "message": _friendly_llm_error(e, own_key)}


def _friendly_llm_error(e: Exception, own_key: bool = False) -> str:
    n = type(e).__name__
    low = str(e).lower()
    if "insufficient_quota" in low or "credit balance" in low or "billing" in low:
        return "The AI account of your company has no credit left. Ask your admin to check billing with the AI provider."
    if own_key and ("Authentication" in n or "PermissionDenied" in n):
        return "Your company's AI key was rejected. Ask your admin to update it in AutoRocket (Company Profile)."
    if "RateLimit" in n:
        return "The AI service is busy right now. Please try again in a moment."
    if "Authentication" in n or "PermissionDenied" in n:
        return "The AI service is not configured correctly. Please contact the administrator."
    if "Timeout" in n or "Connection" in n:
        return "The AI service did not respond in time. Please try again."
    return "Something went wrong while answering. Please try again."
