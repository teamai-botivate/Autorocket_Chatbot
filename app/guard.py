"""SQL guard. The model writes a SELECT; this module makes it safe and tenant-scoped.

Pipeline: parse (Postgres dialect) -> must be ONE read-only SELECT/WITH/UNION -> no forbidden nodes/functions ->
every table must be in the caller's catalog (no schema-qualified names) -> every table reference is REPLACED by a
sub-select that (a) projects only allowed columns, (b) filters to the caller's company, (c) hides soft-deleted rows ->
a row LIMIT is enforced. The tenant id comes from the verified token, never from the model.
The database connection is ALSO read-only (belt and braces): see db.py.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import sqlglot
from sqlglot import exp

from .kb import Catalog, Table
from .policy import ALLOWED_ANON_FUNCS, ALLOWED_TABLE_FUNCS, BLOCKED_FUNC_PREFIXES, BLOCKED_FUNCS

TENANT_RE = re.compile(r"^[A-Za-z0-9_-]{6,64}\Z")
MAX_SQL_CHARS = 8000

_SET_OP = getattr(exp, "SetOperation", exp.Union)
_FORBIDDEN = tuple(
    getattr(exp, n)
    for n in (
        "Insert", "Update", "Delete", "Create", "Drop", "Alter", "AlterTable", "Merge", "Command", "Into", "Lock",
        "Set", "Copy", "Use", "Grant", "TruncateTable", "Transaction", "Commit", "Rollback", "Pragma", "Execute",
        "Analyze", "Describe", "Show", "LoadData", "Refresh", "Comment", "Kill", "Declare", "Attach", "Detach",
    )
    if hasattr(exp, n)
)


class GuardError(ValueError):
    """Message is safe to show to the model/user (it explains what to change)."""


@dataclass
class Guarded:
    sql: str  # what actually runs
    tables: list[str]  # catalog tables referenced
    original: str


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _tally_company_filter(t: Table, ids: "tuple[str, ...]") -> str:
    """Extra WHERE for a user who may open only some Tally companies. A Tally table that cannot be tied to a company is refused."""
    if t.name == "TallyCompany":
        col = "id"
    elif "companyId" in t.all_col_names:
        col = "companyId"
    else:
        raise GuardError(f'Table "{t.name}" cannot be limited to your Tally companies, so it is not available to you.')
    lst = ", ".join("'" + i + "'" for i in ids) or "NULL"
    return f" AND {_q(col)} IN ({lst})"


def _scoped_select(t: Table, cat: Catalog, tenant_id: str, tally_ids: "tuple[str, ...] | None" = None) -> str:
    cols = ", ".join(_q(c.name) for c in t.cols)
    lit = "'" + tenant_id + "'"
    if t.scope == "tenant":
        where = f'{_q("tenantId")} = {lit}'
    else:
        fk, parent_name, ref = t.via  # type: ignore[misc]
        parent = cat.parent(parent_name)
        pw = f'{_q("tenantId")} = {lit}'
        if parent.soft_delete:
            pw += f" AND {_q(parent.soft_delete)} IS NULL"
        where = f"{_q(fk)} IN (SELECT {_q(ref)} FROM {_q(parent_name)} WHERE {pw})"
    if t.soft_delete:
        where += f" AND {_q(t.soft_delete)} IS NULL"
    if tally_ids is not None and t.name.startswith("Tally"):
        where += _tally_company_filter(t, tally_ids)
    return f"SELECT {cols} FROM {_q(t.name)} WHERE {where}"


def _func_name(f: exp.Expression) -> str:
    if isinstance(f, exp.Anonymous):
        return str(f.name).lower()
    try:
        n = str(f.sql_name()).lower()
    except Exception:  # pragma: no cover - defensive
        n = type(f).__name__.lower()
    return n.removeprefix("exploding_")


def guard(sql: str, cat: Catalog, tenant_id: str, max_rows: int, tally_company_ids: "tuple[str, ...] | None" = None, tally_ok: bool = True) -> Guarded:
    """`tally_ok=False`: the login has no Tally access (no `tally` claim) so any Tally* table is refused.
    `tally_company_ids`: the Tally companies this login may open (None = all); Tally tables are then limited to them (fail closed)."""
    if not TENANT_RE.match(tenant_id or ""):
        raise GuardError("Invalid session.")
    for cid in tally_company_ids or ():
        if not TENANT_RE.match(cid or ""):
            raise GuardError("Invalid Tally company access.")
    original = (sql or "").strip().rstrip(";").strip()
    if not original:
        raise GuardError("Empty SQL.")
    if len(original) > MAX_SQL_CHARS:
        raise GuardError("SQL is too long; simplify it.")
    try:
        statements = [s for s in sqlglot.parse(original, read="postgres") if s is not None]
    except Exception as e:  # sqlglot ParseError / TokenError
        raise GuardError(f"SQL could not be parsed: {str(e)[:200]}") from None
    if len(statements) != 1:
        raise GuardError("Send exactly one SELECT statement.")
    root = statements[0]
    if not isinstance(root, (exp.Select, _SET_OP)):
        raise GuardError("Only read-only SELECT queries are allowed.")
    if isinstance(root, exp.Select) and not root.expressions:
        raise GuardError("Empty SELECT.")
    for bad in _FORBIDDEN:
        if root.find(bad):
            raise GuardError("Only read-only SELECT queries are allowed.")

    # functions
    for f in root.find_all(exp.Func):
        n = _func_name(f)
        if n in BLOCKED_FUNCS or n.startswith(BLOCKED_FUNC_PREFIXES):
            raise GuardError(f"Function {n}() is not allowed.")
        if isinstance(f, exp.Anonymous) and n not in ALLOWED_ANON_FUNCS:
            raise GuardError(f"Function {n}() is not allowed.")
    for f in root.find_all(exp.CurrentUser) if hasattr(exp, "CurrentUser") else []:
        raise GuardError("current_user is not allowed.")

    # bare keywords that expose the DB identity (parsed as plain columns when unquoted)
    for c in root.find_all(exp.Column):
        ident = c.this
        if not c.table and isinstance(ident, exp.Identifier) and not ident.quoted and ident.name.lower() in {
            "user", "current_user", "session_user", "current_catalog", "current_role", "current_schema",
        }:
            raise GuardError(f"{ident.name} is not allowed.")

    # tables
    cte_names = {c.alias_or_name.lower() for c in root.find_all(exp.CTE)}
    for cn in cte_names:
        if cat.resolve(cn):
            raise GuardError(f'CTE name "{cn}" clashes with a real table; rename the CTE.')
    refs: list[tuple[exp.Table, Table]] = []
    for t in root.find_all(exp.Table):
        if isinstance(t.this, exp.Func) or not t.name:
            fname = _func_name(t.this) if isinstance(t.this, exp.Func) else ""
            if fname in ALLOWED_TABLE_FUNCS:
                continue
            raise GuardError("Only generate_series() is allowed as a table function.")
        if t.db or t.catalog:
            raise GuardError("Schema-qualified tables are not allowed; use the plain table name.")
        if t.name.lower() in cte_names:
            continue
        info = cat.resolve(t.name)
        if not info:
            raise GuardError(f'Table "{t.name}" is unknown or not accessible. Use search_schema to find the right table.')
        refs.append((t, info))
    used = sorted({i.name for _, i in refs})
    if not tally_ok and any(n.startswith("Tally") for n in used):
        raise GuardError("Tally data is not available for your login.")

    # replace every real table by its tenant-scoped, column-restricted sub-select
    for node, info in refs:
        alias = node.alias or info.name
        sub = sqlglot.parse_one(_scoped_select(info, cat, tenant_id, tally_company_ids), read="postgres")
        node.replace(exp.Subquery(this=sub, alias=exp.TableAlias(this=exp.to_identifier(alias, quoted=True))))

    # row cap
    if isinstance(root, exp.Select):
        lim = root.args.get("limit")
        cur = None
        if lim is not None:
            try:
                cur = int(lim.expression.name)
            except Exception:
                cur = None
        if cur is None or cur > max_rows:
            root = root.limit(max_rows)
        final = root.sql(dialect="postgres")
    else:
        final = f"SELECT * FROM ({root.sql(dialect='postgres')}) AS _q LIMIT {int(max_rows)}"
    return Guarded(sql=final, tables=used, original=original)
