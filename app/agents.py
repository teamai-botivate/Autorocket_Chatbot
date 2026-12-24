"""Agent definitions (AI CFO, AI COO, ...). Each agent = persona + the slice of data it may use + the screens it reads first.

Definitions live in data/agents/<key>.json (built from the AutoRocket code: KPI rules, tables, screen endpoints).
An agent can only NARROW what the signed-in user may see (agent ∩ role), never widen it.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache

from .config import ROOT
from .policy import Principal

ORDER = ["cfo", "coo", "sales", "purchase", "hr", "strategy", "implementer", "accountant", "super"]
# Normal users do not get the finance agents (the data behind them is admin-only in the app).
ADMIN_ONLY_AGENTS = {"cfo", "accountant"}


# Card look (icon/colour/tagline). Product copy for the home screen.
CARDS = {
    "cfo": {"icon": "💰", "color": "#b98c80", "tagline": "Budgets, payments and cash"},
    "coo": {"icon": "⚙️", "color": "#7aa7e6", "tagline": "Orders, dispatch, tasks and maintenance"},
    "sales": {"icon": "📈", "color": "#58a784", "tagline": "Leads, enquiries and quotations"},
    "purchase": {"icon": "🛒", "color": "#db8f84", "tagline": "Indents, purchase orders and vendors"},
    "hr": {"icon": "👥", "color": "#9a86df", "tagline": "People, attendance and leave"},
    "strategy": {"icon": "🧭", "color": "#d26f95", "tagline": "Company scorecard and trends"},
    "implementer": {"icon": "🧩", "color": "#6366f1", "tagline": "Setup, access and how-to"},
    "accountant": {"icon": "📒", "color": "#c07a5a", "tagline": "Tally: outstanding, P&L, GST"},
    "super": {"icon": "🚀", "color": "#2a2470", "tagline": "Everything in AutoRocket"},
}


@dataclass(frozen=True)
class AgentDef:
    key: str
    name: str
    tagline: str
    icon: str
    color: str
    persona: str
    tables: frozenset[str] | None  # None = every table the role may use
    endpoints: frozenset[str] | None  # None = every screen endpoint
    kpis: list[dict] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)
    routing: str = ""
    sql_roles: frozenset[str] | None = None  # None = SQL for every role; else only these roles may run SQL (screens still enforce access)
    knowledge: bool = False  # answers from a knowledge base (data/knowledge/<key>/*.md routed per question) instead of company data
    use_tools: bool = True  # False = no SQL and no screen tools (the Implementer only explains how AutoRocket works)


@lru_cache
def _load() -> dict[str, AgentDef]:
    out: dict[str, AgentDef] = {}
    d = ROOT / "data" / "agents"
    for key in ORDER:
        f = d / f"{key}.json"
        if not f.exists():
            continue
        j = json.loads(f.read_text(encoding="utf-8"))
        is_super = key == "super"
        card = {**CARDS.get(key, {}), **j.get("card", {})}
        out[key] = AgentDef(
            key=key,
            name=j.get("name", key),
            tagline=card.get("tagline") or j.get("tagline", ""),
            icon=card.get("icon", "🤖"),
            color=card.get("color", "#4f46e5"),
            persona=j.get("persona", ""),
            tables=None if is_super else frozenset(j.get("domain_tables", [])),
            endpoints=None if is_super else frozenset(j.get("screen_endpoints", [])),
            kpis=j.get("kpis", []),
            conflicts=j.get("conflicts", []),
            suggestions=j.get("suggested_questions", [])[:8],
            routing=j.get("routing", ""),
            sql_roles=frozenset(r.upper() for r in j["sql_roles"]) if j.get("sql_roles") else None,
            knowledge=bool(j.get("knowledge", False)),
            use_tools=bool(j.get("use_tools", True)),
        )
    return out


def get_agent(key: str) -> AgentDef | None:
    return _load().get(key)


def allowed_for(p: Principal) -> list[AgentDef]:
    """Role rule AND the token's `agents` claim (AutoRocket's AI Boardroom permissions). The claim only narrows."""
    ag = _load()
    out = []
    for k in ORDER:
        if k not in ag or (not p.is_admin and k in ADMIN_ONLY_AGENTS):
            continue
        if p.agents is not None and k not in p.agents:
            continue
        if k == "accountant" and not p.tally_pages:  # the Accountant reads Tally; no Tally page in the token = no Accountant
            continue
        out.append(ag[k])
    return out


_TBL_RE = None


def consulted_agents(tool: str, args: dict, limit: int = 2) -> list[AgentDef]:
    """Which department agents own the data a tool call reads (for the Super Agent's "asking AI HR Head ..." stage line).
    Screens: the agents that list the endpoint. Tables: the agents whose domain tables overlap most with the tables named."""
    import re

    global _TBL_RE
    ag = [_load()[k] for k in ORDER if k in _load() and k not in ("super", "implementer")]
    if tool == "app_api":
        key = str(args.get("endpoint", ""))
        own = [a for a in ag if a.endpoints and key in a.endpoints]
        # one screen, one agent: the agent whose name prefixes the screen key (hr_attendance_daily -> HR), else the first department
        # owner; Strategy is a broad overview agent and is named only when it is the sole owner
        pref = [a for a in own if key.startswith(a.key + "_")]
        return (pref or [a for a in own if a.key != "strategy"] or own)[:1]
    names: set[str] = set()
    if tool == "describe_tables":
        names = {str(x) for x in (args.get("tables") or [])}
    elif tool in ("run_sql", "export_report"):
        _TBL_RE = _TBL_RE or re.compile(r'"([A-Za-z_][A-Za-z0-9_]*)"')
        sqls = [str(args.get("sql", ""))] + [str(x.get("sql", "")) for x in (args.get("sections") or []) if isinstance(x, dict)]
        names = set(_TBL_RE.findall(" ".join(sqls)))
    def cover(pool: list[AgentDef]) -> list[AgentDef]:
        out: list[AgentDef] = []
        left = set(names)
        while left and len(out) < limit:  # greedy cover: the most specific agent for the tables still unexplained
            cand = [a for a in pool if a.tables and left & a.tables and a not in out]
            if not cand:
                break
            best = max(cand, key=lambda a: (len(left & a.tables), -len(a.tables)))
            out.append(best)
            left -= best.tables
        return out

    # Strategy is a broad overview agent that lists tables of every department: name it only when no department agent owns them
    return cover([a for a in ag if a.key != "strategy"]) or cover(ag)


def can_use(p: Principal, key: str) -> bool:
    return any(a.key == key for a in allowed_for(p))


def kpi_text(a: AgentDef, limit: int = 3200) -> str:
    """The agent's KPI rules, as the AutoRocket screens compute them (goes into the system prompt)."""
    lines = []
    for k in a.kpis:
        lines.append(f"- {k.get('name','')}: {k.get('plain_definition','')} | Get it: {k.get('how_to_get','')} | Shown on: {k.get('screen','')}" + (f" | Note: {k['caveat']}" if k.get("caveat") else ""))
    text = "\n".join(lines)
    if a.conflicts:
        text += "\nKnown differences between screens (state which reading you use):\n" + "\n".join(f"- {c}" for c in a.conflicts[:8])
    return text[:limit * 2]
