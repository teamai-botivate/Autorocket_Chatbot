"""Schema knowledge base: what the model may know about, and how each table is tenant-scoped.

Built from data/autorocket_schema.json (generated from the Prisma schema + per-column meanings).
A `Catalog` is built per principal (role) and is the single source of truth for the SQL guard.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache

from .config import ROOT
from .policy import Principal, column_allowed, table_allowed

SCHEMA_PATH = ROOT / "data" / "autorocket_schema.json"
IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
SOFT_DELETE_COLS = ("deletedAt",)  # rows with this set are treated as deleted automatically


@dataclass
class Col:
    name: str
    type: str
    desc: str
    nullable: bool


@dataclass
class Table:
    name: str
    description: str
    cols: list[Col]
    used_for: list[str]
    rules: list[str]
    unsure: list[str]
    relations: list[dict]
    scope: str  # "tenant" | "via"
    via: tuple[str, str, str] | None = None  # (fk column, parent table, parent ref column)
    soft_delete: str | None = None
    all_col_names: set[str] = field(default_factory=set)


@lru_cache
def _raw() -> dict:
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        return json.load(f)


def _safe(name: str) -> bool:
    return bool(IDENT_RE.match(name))


class Catalog:
    def __init__(self, p: Principal):
        raw = _raw()
        self.enums: dict[str, list[str]] = {k: v.get("values", []) for k, v in raw["enums"].items()}
        raw_tables: dict = raw["tables"]
        self.tables: dict[str, Table] = {}
        for name, t in raw_tables.items():
            if not _safe(name) or not table_allowed(name, p):
                continue
            cols = [
                Col(c["db_name"], c["type"], c.get("description", ""), bool(c.get("nullable")))
                for c in t["columns"]
                if _safe(c["db_name"]) and column_allowed(c["db_name"], p)
            ]
            names = {c["db_name"] for c in t["columns"]}
            scope, via = None, None
            if t.get("tenant_scoped") and "tenantId" in names:
                scope = "tenant"
            else:
                for r in t.get("relations", []):
                    parent = raw_tables.get(r.get("to_table", ""))
                    fks, refs = r.get("fk_columns") or [], r.get("ref_columns") or []
                    if (
                        parent and not r.get("many") and len(fks) == 1 and len(refs) == 1
                        and parent.get("tenant_scoped") and table_allowed(r["to_table"], p)
                        and _safe(fks[0]) and _safe(refs[0]) and fks[0] in names
                    ):
                        scope, via = "via", (fks[0], r["to_table"], refs[0])
                        break
            if scope is None or not cols:
                continue
            sd = next((s for s in SOFT_DELETE_COLS if s in names), None)
            self.tables[name] = Table(
                name=name, description=t.get("description", ""), cols=cols,
                used_for=t.get("used_for", []), rules=t.get("rules", []), unsure=t.get("unsure", []),
                relations=t.get("relations", []), scope=scope, via=via, soft_delete=sd, all_col_names=names,
            )
        # a "via" table is only usable if its parent is usable as a direct tenant table
        for n in [n for n, t in self.tables.items() if t.scope == "via"]:
            parent = self.tables.get(self.tables[n].via[1])  # type: ignore[index]
            if not parent or parent.scope != "tenant":
                del self.tables[n]
        self._all = self.tables  # full (role-level) set; `tables` may later be narrowed by restrict()
        self._lower = {n.lower(): n for n in self.tables}
        self._index_cache: str | None = None

    def parent(self, name: str) -> Table:
        """Parent table used for tenant scoping of 'via' tables (may be outside an agent's narrowed table set)."""
        return self._all[name]

    def restrict(self, names: set[str] | None) -> "Catalog":
        """A view limited to `names` (an agent's domain). None = no narrowing. Never widens."""
        if names is None:
            return self
        c = object.__new__(Catalog)
        c.enums = self.enums
        c._all = self._all
        keep = {n for n in names} | {x.lower() for x in names}
        c.tables = {n: t for n, t in self.tables.items() if n in names or n.lower() in keep}
        c._lower = {n.lower(): n for n in c.tables}
        c._index_cache = None
        return c

    # ---- resolution ---------------------------------------------------------------------------------------------
    def resolve(self, name: str) -> Table | None:
        t = self.tables.get(name)
        if t:
            return t
        real = self._lower.get(name.lower())
        return self.tables.get(real) if real else None

    # ---- text for the model -------------------------------------------------------------------------------------
    def index_text(self) -> str:
        """One line per usable table (name, tenant scope, short meaning). Cached; goes into the system prompt."""
        if self._index_cache is None:
            lines = []
            for n in sorted(self.tables, key=str.lower):
                t = self.tables[n]
                d = (t.description or "").replace("\n", " ")
                d = d[:115] + ("…" if len(d) > 115 else "")
                lines.append(f"{n} — {d}")
            self._index_cache = "\n".join(lines)
        return self._index_cache

    def search(self, query: str, limit: int = 8) -> list[Table]:
        words = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) > 1]
        if not words:
            return []
        scored: list[tuple[float, str]] = []
        for n, t in self.tables.items():
            nl = n.lower()
            hay_desc = " ".join([t.description, *t.used_for]).lower()
            hay_cols = " ".join(f"{c.name} {c.desc}" for c in t.cols).lower()
            s = 0.0
            for w in words:
                if w in nl:
                    s += 5 if nl == w else 3
                if w in hay_desc:
                    s += 2
                if w in hay_cols:
                    s += 0.5
            if s:
                scored.append((s, n))
        scored.sort(key=lambda x: (-x[0], x[1]))
        return [self.tables[n] for _, n in scored[:limit]]

    def describe(self, names: list[str]) -> str:
        out = []
        for raw in names[:6]:
            t = self.resolve(str(raw))
            if not t:
                out.append(f"## {raw}\nNot available (unknown table or you have no access).")
                continue
            lines = [f"## \"{t.name}\" — {t.description}"]
            if t.scope == "via":
                lines.append(f"(No tenantId column: automatically limited to your company through \"{t.via[1]}\".\"{t.via[2]}\".)")  # type: ignore[index]
            if t.soft_delete:
                lines.append(f"(Rows with \"{t.soft_delete}\" set are hidden automatically.)")
            if t.rules:
                lines.append("Rules: " + " | ".join(t.rules))
            if t.used_for:
                lines.append("Typical questions: " + " | ".join(t.used_for[:4]))
            lines.append("Columns (quote every name; camelCase is case-sensitive):")
            for c in t.cols:
                ty = c.type
                if ty.startswith("enum:"):
                    vals = self.enums.get(ty[5:], [])
                    ty = "enum[" + ",".join(vals[:25]) + ("…" if len(vals) > 25 else "") + "]"
                lines.append(f"- \"{c.name}\" {ty}{'' if not c.nullable else ' null'}: {c.desc}"[:330])
            rel = []
            for r in t.relations:
                if r.get("many") or not r.get("fk_columns"):
                    continue
                tt = r.get("to_table")
                if tt in self.tables:
                    rel.append(f"\"{t.name}\".\"{r['fk_columns'][0]}\" -> \"{tt}\".\"{(r.get('ref_columns') or ['id'])[0]}\"")
            for ot in self.tables.values():  # reverse FKs from other usable tables
                for r in ot.relations:
                    if r.get("to_table") == t.name and not r.get("many") and r.get("fk_columns"):
                        rel.append(f"\"{ot.name}\".\"{r['fk_columns'][0]}\" -> \"{t.name}\".\"{(r.get('ref_columns') or ['id'])[0]}\"")
            if rel:
                lines.append("Joins: " + "; ".join(dict.fromkeys(rel))[:900])
            if t.unsure:
                lines.append("Unverified: " + " | ".join(t.unsure[:3]))
            out.append("\n".join(lines))
        return "\n\n".join(out)


_cache: dict[bool, Catalog] = {}


def catalog_for(p: Principal) -> Catalog:
    """Catalogs only depend on admin / non-admin, so keep two."""
    key = p.is_admin
    if key not in _cache:
        _cache[key] = Catalog(p)
    return _cache[key]
