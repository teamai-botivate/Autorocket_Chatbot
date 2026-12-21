"""Knowledge routing for the Implementer agent (how-to / setup / access).

The Implementer has no data tools. For each question we pick 1-3 knowledge files from data/knowledge/implementer/
by keywords (English/Hinglish) and give them to the model as the ONLY source of truth.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from .config import ROOT

KB_DIR = Path(ROOT) / "data" / "knowledge" / "implementer"
MAX_FILES = 3
FALLBACK = ("core_overview", "core_access")

LABELS = {
    "core_access": "Roles and access", "core_boardroom_agents": "AI agents", "core_overview": "AutoRocket overview",
    "core_setup_order": "Setup order", "wf_checklist_delegation": "Checklist and Delegation",
    "wf_finance_tally_mis": "Finance, Tally and MIS", "wf_hr": "HR", "wf_maintenance_production": "Maintenance and Production",
    "wf_management_followup": "Management follow-up", "wf_order_dispatch_lead": "Lead to Order and Order to Dispatch",
    "wf_owner_dashboard": "Owner Dashboard", "wf_petty_cash_mom_docs": "Petty cash, MOM and Documents",
    "wf_process_control": "Process Control", "wf_purchase": "Purchase", "wf_store_fms": "Store FMS",
}

TOPICS: dict[str, list[str]] = {
    "core_access": ["access", "permission", "role", "admin", "superadmin", "user ", "menu", "sidebar", "visible", "dikh", "login", "password", "rights", "allow", "grant", "give access"],
    "core_boardroom_agents": ["agent", "boardroom", "ai cfo", "ai coo", "chatbot", "ai chat", "assistant", "implementer"],
    "core_overview": ["overview", "what is autorocket", "modules", "kya hai", "introduction", "all systems"],
    "core_setup_order": ["setup", "set up", "start", "onboard", "shuru", "first", "order of", "implementation", "configure", "kahan se", "new company", "naye company", "go live"],
    "wf_checklist_delegation": ["checklist", "delegation", "task", "recurring", "assign", "doer", "reminder"],
    "wf_finance_tally_mis": ["tally", "finance", "mis", "gst", "ledger", "voucher", "payment workflow", "outstanding", "receivable", "payable", "books"],
    "wf_hr": ["hr", "leave", "attendance", "employee", "salary", "payroll", "gate pass", "recruit", "candidate", "joining", "training", "indent"],
    "wf_maintenance_production": ["maintenance", "machine", "breakdown", "production", "job card", "spare", "work order", "bom", "repair"],
    "wf_management_followup": ["follow-up", "follow up", "followup", "executive assistant", "management", "ea "],
    "wf_order_dispatch_lead": ["lead", "enquiry", "quotation", "order", "dispatch", "invoice", "o2d", "l2o", "complaint", "customer", "delivery"],
    "wf_owner_dashboard": ["owner dashboard", "dashboard", "today report", "systems & stages", "alerts", "quick action"],
    "wf_petty_cash_mom_docs": ["petty", "mom", "meeting", "minutes", "document", "doc ", "subscription", "insurance", "loan", "expense"],
    "wf_process_control": ["process control", "delay", "stage", "bottleneck", "tat", "turnaround"],
    "wf_purchase": ["purchase", "po ", "indent", "vendor", "material", "quotation", "three party", "lab test", "lift", "receipt", "kharid"],
    "wf_store_fms": ["store", "stock", "inventory", "grn", "issue", "gate entry", "godown"],
}


@lru_cache
def _file(name: str) -> str:
    p = KB_DIR / f"{name}.md"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def available() -> list[str]:
    return sorted(p.stem for p in KB_DIR.glob("*.md")) if KB_DIR.exists() else []


def route_topics(message: str, history_text: str = "") -> list[str]:
    """1-3 knowledge files for this question (the question counts 3x more than earlier messages)."""
    q = " " + re.sub(r"\s+", " ", (message or "").lower()) + " "
    h = " " + re.sub(r"\s+", " ", (history_text or "").lower()) + " "
    have = set(available())
    scores: dict[str, int] = {}
    for name, words in TOPICS.items():
        if name not in have:
            continue
        sc = 0
        for w in words:
            if w in q:
                sc += 3
            elif w in h:
                sc += 1
        if sc:
            scores[name] = sc
    ranked = [n for n, _ in sorted(scores.items(), key=lambda kv: -kv[1])][:MAX_FILES]
    return ranked or [n for n in FALLBACK if n in have]


def knowledge_text(files: list[str]) -> str:
    parts = [f"## KNOWLEDGE FILE: {f}\n{_file(f)}" for f in files if _file(f)]
    return "\n\n".join(parts)


def topic_label(files: list[str]) -> str:
    return ", ".join(LABELS.get(f, f) for f in files)
