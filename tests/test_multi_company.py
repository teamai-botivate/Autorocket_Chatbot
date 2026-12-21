"""Organisation view ("All Companies"): claims, per-company SQL fan-out, totals, screen header, prompt, key fallback, meta."""
import asyncio
import json
from types import SimpleNamespace as NS

import httpx
import pytest
from fastapi.testclient import TestClient

import app.agent as agent
from app import appapi, tenantkey
from app.auth import verify_token
from app.config import get_settings
from app.policy import Principal

from test_api import Block, SECRET, TENANT, fake_client, token  # noqa: F401

CB, CC = "comp-bbbbbb", "comp-cccccc"
COMPS = [{"id": TENANT, "name": "Alpha Pvt"}, {"id": CB, "name": "Beta LLP"}, {"id": CC, "name": "Gamma Ltd"}]


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("DEMO_ACCESS_KEY", "k")
    monkeypatch.setenv("DATABASE_URL", "")
    get_settings.cache_clear()
    tenantkey.invalidate()
    yield
    get_settings.cache_clear()
    tenantkey.invalidate()


def H(role="SUPERADMIN", **c):
    return {"Authorization": "Bearer " + token(role, **c)}


def multi_p(role="SUPERADMIN"):
    return Principal("u1", TENANT, role, "T", "Alpha Pvt", multi_company=True, companies=tuple((c["id"], c["name"]) for c in COMPS), tally_pages=("overview",))


# ---------- claims ----------
def test_companies_claim_parsed():
    p = verify_token(token("ADMIN", companies=COMPS))
    assert p.multi_company and p.companies == ((TENANT, "Alpha Pvt"), (CB, "Beta LLP"), (CC, "Gamma Ltd"))


@pytest.mark.parametrize("comps", [
    [{"id": TENANT, "name": "Only"}],  # one company
    [{"id": CB, "name": "B"}, {"id": CC, "name": "C"}],  # home company missing
    [{"id": TENANT}, {"id": "bad id!"}],  # second id invalid
    "x", None, [1, 2],
])
def test_companies_claim_bad_or_home_missing_is_absent(comps):
    p = verify_token(token("ADMIN", companies=comps))
    assert not p.multi_company and p.companies == ()


def test_companies_claim_dedup_cap_and_name_clean():
    many = [{"id": TENANT, "name": "A\nB" + "x" * 200}] + [{"id": f"comp-{i:06d}", "name": f"C{i}"} for i in range(20)] + [{"id": TENANT, "name": "dup"}]
    p = verify_token(token("ADMIN", companies=many))
    assert len(p.companies) == 10 and len({c[0] for c in p.companies}) == 10
    assert "\n" not in p.companies[0][1] and len(p.companies[0][1]) <= 80


# ---------- SQL fan-out ----------
SQL = 'SELECT count(*) AS n, sum("totalAmount") AS amt, avg("totalAmount") AS avg_amt FROM "purchase_orders"'


def run_multi(fake_db, p=None, sql=SQL):
    from app.kb import catalog_for

    p = p or multi_p()
    trace: dict = {}
    s = get_settings()
    text, err = asyncio.run(agent._run_sql_multi(p, sql, catalog_for(p), trace, s))
    return text, err, trace


def test_fanout_runs_each_company_with_its_own_id_only(monkeypatch):
    ran = []

    async def fake_db(sql, max_rows, timeout):
        ran.append(sql)
        co = TENANT if TENANT in sql else CB if CB in sql else CC
        n = {TENANT: 3, CB: 5, CC: 0}[co]
        return {"columns": ["n", "amt", "avg_amt"], "rows": [[n, n * 100, 100]], "row_count": 1, "truncated": False}

    monkeypatch.setattr(agent, "run_read_only", fake_db)
    text, err, tr = run_multi(fake_db)
    assert not err and len(ran) == 3
    for sql in ran:  # every run mentions exactly ONE company id: never a cross-company query
        assert sum(c in sql for c in (TENANT, CB, CC)) == 1
    assert "=== Company: Alpha Pvt ===" in text and "=== Company: Beta LLP ===" in text and "=== Company: Gamma Ltd ===" in text
    assert "ALL COMPANIES TOTAL (computed by the system)" in text
    assert "n: 8; amt: 800; avg_amt: -" in text  # ratio-like column is not added up
    assert tr["companies"] == 3 and tr["rows"] == 3 and tr["sql"] == SQL


def test_empty_and_failed_companies_are_labelled_not_skipped(monkeypatch):
    async def fake_db(sql, max_rows, timeout):
        if CB in sql:
            raise RuntimeError('relation "secret_table" does not exist for host db-internal')
        if CC in sql:
            return {"columns": ["n"], "rows": [], "row_count": 0, "truncated": False}
        return {"columns": ["n"], "rows": [[4]], "row_count": 1, "truncated": False}

    monkeypatch.setattr(agent, "run_read_only", fake_db)
    text, err, _ = run_multi(fake_db, sql='SELECT count(*) AS n FROM "purchase_orders"')
    assert not err
    assert "Could not read this company's data right now." in text and "No records for this company." in text
    assert "secret_table" not in text and "db-internal" not in text  # raw DB errors never leak
    assert "ALL COMPANIES TOTAL" not in text and "No combined total" in text  # a company is missing -> no total


def test_all_failed_is_an_error_result(monkeypatch):
    async def fake_db(*a):
        raise RuntimeError('column "zzz" does not exist')

    monkeypatch.setattr(agent, "run_read_only", fake_db)
    text, err, tr = run_multi(fake_db)
    assert err is True and text.startswith("Database error:") and 'column "zzz"' in text and tr["error"]


def test_multi_row_results_have_no_total(monkeypatch):
    async def fake_db(sql, *a):
        return {"columns": ["vendor", "amt"], "rows": [["A", 1], ["B", 2]], "row_count": 2, "truncated": False}

    monkeypatch.setattr(agent, "run_read_only", fake_db)
    text, err, tr = run_multi(fake_db, sql='SELECT "id" AS vendor, 1 AS amt FROM "Vendor"')
    assert not err and "ALL COMPANIES TOTAL" not in text and "your own sums" in text and tr["rows"] == 6


def test_totals_mixed_columns_and_decimal_safety():
    t = agent._multi_total(["name", "amt", "conversion_rate", "qty", "empty"], [["A", 0.1, 5, 2, None], ["B", 0.2, 6, None, None]])
    assert t == "name: -; amt: 0.3; conversion_rate: -; qty: 2; empty: -"  # 0.1 + 0.2 is exactly 0.3 (Decimal), not 0.30000000000000004
    assert agent._multi_total(["x"], [["a"], [1]]) == "x: -"  # text mixed with numbers is never added


def test_concurrency_is_capped(monkeypatch):
    state = {"cur": 0, "max": 0}

    async def fake_db(sql, *a):
        state["cur"] += 1
        state["max"] = max(state["max"], state["cur"])
        await asyncio.sleep(0.01)
        state["cur"] -= 1
        return {"columns": ["n"], "rows": [[1]], "row_count": 1, "truncated": False}

    monkeypatch.setattr(agent, "run_read_only", fake_db)
    big = Principal("u1", TENANT, "SUPERADMIN", "T", "A", multi_company=True,
                    companies=tuple((f"comp-{i:06d}" if i else TENANT, f"C{i}") for i in range(8)), tally_pages=("overview",))
    text, err, _ = run_multi(fake_db, p=big, sql='SELECT count(*) AS n FROM "Vendor"')
    assert not err and state["max"] <= agent.MULTI_SQL_CONCURRENCY and text.count("=== Company:") == 8


def test_single_company_path_unchanged(monkeypatch):
    ran = []

    async def fake_db(sql, *a):
        ran.append(sql)
        return {"columns": ["n"], "rows": [[7]], "row_count": 1, "truncated": False}

    monkeypatch.setattr(agent, "run_read_only", fake_db)
    p = Principal("u1", TENANT, "SUPERADMIN", "T", "A", tally_pages=("overview",))
    text, err = asyncio.run(agent._exec_tool(p, "run_sql", {"sql": 'SELECT count(*) AS n FROM "Vendor"', "purpose": "x"}, {}, "", None))
    assert not err and "Company:" not in text and len(ran) == 1 and TENANT in ran[0]


# ---------- screens ----------
def test_screen_header_only_in_multi_mode(monkeypatch):
    seen = []

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, headers=None):
            seen.append(headers)
            return httpx.Response(200, json={"data": {"stats": {"total": 1}}})

    monkeypatch.setattr(appapi.httpx, "AsyncClient", FakeClient)
    asyncio.run(appapi.call("cd_dashboard_today_split", {}, "tok"))
    asyncio.run(appapi.call("cd_dashboard_today_split", {}, "tok", org_all=True))
    assert "X-Org-View-Mode" not in seen[0] and seen[1]["X-Org-View-Mode"] == "all" and seen[1]["Authorization"] == "Bearer tok"
    # wired from the tool: multi principal -> header
    seen.clear()
    asyncio.run(agent._exec_tool(multi_p(), "app_api", {"endpoint": "cd_dashboard_today_split", "purpose": "x"}, {}, "tok", None))
    asyncio.run(agent._exec_tool(Principal("u1", TENANT, "SUPERADMIN"), "app_api", {"endpoint": "cd_dashboard_today_split", "purpose": "x"}, {}, "tok", None))
    assert seen[0].get("X-Org-View-Mode") == "all" and "X-Org-View-Mode" not in seen[1]


# ---------- prompt ----------
def test_dynamic_block_names_companies_static_block_identical():
    single = Principal("u1", TENANT, "SUPERADMIN", "T", "Alpha Pvt", tally_pages=("overview",))
    multi = multi_p()
    from app import agents as A

    ag = A.get_agent("hr")
    sb_single, sb_multi = agent.system_blocks(single, ag, False), agent.system_blocks(multi, ag, False)
    assert sb_single[0]["text"] == sb_multi[0]["text"] and sb_single[0]["cache_control"] == sb_multi[0]["cache_control"]  # cache stays valid
    d_single, d_multi = sb_single[1]["text"], sb_multi[1]["text"]
    assert "ORGANISATION VIEW" not in d_single and "ORGANISATION VIEW" in d_multi
    assert "Alpha Pvt, Beta LLP, Gamma Ltd" in d_multi and CB not in d_multi and CC not in d_multi  # names only, no ids
    assert "ALL COMPANIES TOTAL" in d_multi


# ---------- chat: key fallback, accountant, meta ----------
def _chat(client, **claims):
    return client.post("/api/chat", json={"message": "hi", "history": [], "agent": "hr"}, headers=H("SUPERADMIN", **claims))


def test_key_falls_back_to_another_company_of_the_organisation(monkeypatch):
    from app.main import app

    asked = []

    async def fake_resolve(tid):
        asked.append(tid)
        return tenantkey.TenantKey("anthropic", "sk-ant-api03-" + "k" * 30) if tid == CB else None

    scripts = [{"events": [NS(type="content_block_delta", delta=NS(type="text_delta", text="ok"))], "content": [Block(type="text", text="ok")], "stop": "end_turn"}]
    seen, built = [], []
    fc = fake_client(scripts, seen)
    monkeypatch.setattr(tenantkey, "resolve", fake_resolve)
    monkeypatch.setattr(agent, "client_for", lambda tk: (built.append(tk), fc)[1])
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    get_settings.cache_clear()
    r = _chat(TestClient(app), companies=COMPS)
    evs = [json.loads(l[5:]) for l in r.text.split("\n\n") if l.startswith("data:")]
    assert evs[-1]["type"] == "done" and asked == [TENANT, CB] and built[0].provider == "anthropic"  # only ids from the token, in order, stops at the first key
    # the model saw the organisation view paragraph
    assert "ORGANISATION VIEW" in seen[0]["system"][1]["text"]


def test_no_key_anywhere_in_organisation_is_the_clear_message(monkeypatch):
    from app.main import app

    async def none(tid):
        return None

    monkeypatch.setattr(tenantkey, "resolve", none)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    get_settings.cache_clear()
    r = _chat(TestClient(app), companies=COMPS)
    assert r.status_code == 409 and "Company Profile" in r.json()["detail"]


def test_accountant_still_409_and_tally_blocked_for_sql():
    from app.main import app

    r = TestClient(app).post("/api/chat", json={"message": "gst?", "agent": "accountant"}, headers=H("SUPERADMIN", companies=COMPS))
    assert r.status_code == 409
    p = multi_p()  # even with a tally claim, the Tally books are never read in the organisation view
    out = asyncio.run(agent._exec_tool(p, "run_sql", {"sql": 'SELECT count(*) AS n FROM "TallyVoucher"', "purpose": "x"}, {}, "", None))
    assert out[1] is True and out[0].startswith("Not allowed / invalid")


def test_meta_reports_multi_company_fields():
    from app.main import app

    c = TestClient(app)
    j = c.get("/api/meta", headers=H("SUPERADMIN", companies=COMPS)).json()
    assert j["multi_company"] is True and j["companies"] == ["Alpha Pvt", "Beta LLP", "Gamma Ltd"]
    assert "3 companies" in j["access"]["scope"] and j["access"]["multi_company"] is True
    j = c.get("/api/meta", headers=H("SUPERADMIN")).json()
    assert j["multi_company"] is False and j["companies"] == [] and "Only this company" in j["access"]["scope"]
