"""AI Boardroom drop-in: token claims (agents / companies / tally), iframe headers, /workspace/<agent>, Tally company scoping."""
import pytest
from fastapi.testclient import TestClient

from app import agents as A
from app.auth import AuthError, verify_token
from app.config import get_settings
from app.guard import GuardError, guard
from app.kb import Catalog
from app.policy import Principal

from test_api import SECRET, TENANT, token  # noqa: F401


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("DEMO_ACCESS_KEY", "k")
    monkeypatch.delenv("FRAME_ANCESTORS", raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def H(role="SUPERADMIN", **c):
    return {"Authorization": "Bearer " + token(role, **c)}


# ---------- claims ----------
def test_claims_parsed_defensively():
    p = verify_token(token("ADMIN", agents=["CFO", " coo ", 5, ""], companies=[{"id": TENANT, "name": "A"}, {"id": "comp-bbbbbb"}],
                           tally={"pages": ["gst", 3], "companyIds": ["c1", 9]}))
    assert p.agents == ("cfo", "coo") and p.multi_company is True
    assert p.tally_pages == ("gst",) and p.tally_company_ids == ("c1",)
    p = verify_token(token("ADMIN"))
    assert p.agents is None and p.multi_company is False and p.tally_pages == ("overview",) and p.tally_company_ids is None


@pytest.mark.parametrize("claims", [
    {"agents": "cfo", "companies": "x", "tally": "yes"},
    {"agents": {"a": 1}, "companies": [{"id": "only-one"}], "tally": {"pages": "gst"}},
    {"companies": [{"name": "no id"}, {"name": "no id 2"}], "tally": {"companyIds": ["c1"]}},
])
def test_bad_claim_types_are_treated_as_absent(claims):
    p = verify_token(token("ADMIN", tally=..., **claims) if "tally" not in claims else token("ADMIN", **claims))
    assert p.agents is None and p.multi_company is False and p.tally_pages is None and p.tally_company_ids is None


def test_tally_company_ids_null_means_all_companies():
    p = verify_token(token("SUPERADMIN", tally={"pages": ["pl"], "companyIds": None}))
    assert p.tally_pages == ("pl",) and p.tally_company_ids is None


def test_bad_token_still_rejected():
    with pytest.raises(AuthError):
        verify_token("nope")


# ---------- agents narrowing ----------
def keys(p):
    return [a.key for a in A.allowed_for(p)]


def test_agents_claim_narrows_never_widens():
    admin = Principal("u", "t", "ADMIN", tally_pages=("pl",))
    assert len(keys(admin)) == 9
    assert keys(Principal("u", "t", "ADMIN", agents=("coo", "sales"), tally_pages=("pl",))) == ["coo", "sales"]
    # a plain USER is not given the finance agents even if the token lists them
    u = Principal("u", "t", "USER", agents=("cfo", "accountant", "hr"), tally_pages=("pl",))
    assert keys(u) == ["hr"]
    assert A.can_use(u, "hr") and not A.can_use(u, "cfo") and not A.can_use(u, "coo")
    assert keys(Principal("u", "t", "ADMIN", agents=(), tally_pages=("pl",))) == []
    assert keys(Principal("u", "t", "ADMIN", agents=("nonsense", "boardroom"), tally_pages=("pl",))) == []


def test_accountant_needs_a_tally_page():
    assert "accountant" not in keys(Principal("u", "t", "SUPERADMIN"))
    assert "accountant" not in keys(Principal("u", "t", "SUPERADMIN", tally_pages=()))
    assert "accountant" in keys(Principal("u", "t", "SUPERADMIN", tally_pages=("gst",)))


def test_api_agents_and_chat_403_for_non_granted_agent(monkeypatch):
    from app.main import app

    c = TestClient(app)
    j = c.get("/api/agents", headers=H("ADMIN", agents=["cfo", "hr"])).json()
    assert [a["key"] for a in j["agents"]] == ["cfo", "hr"]
    r = c.post("/api/chat", json={"message": "hi", "agent": "coo"}, headers=H("ADMIN", agents=["cfo", "hr"]))
    assert r.status_code == 403
    no_tally = c.get("/api/agents", headers=H("SUPERADMIN", tally=...)).json()
    assert "accountant" not in [a["key"] for a in no_tally["agents"]] and len(no_tally["agents"]) == 8


def test_accountant_409_in_all_companies_mode():
    from app.main import app

    comps = [{"id": TENANT, "name": "A"}, {"id": "comp-bbbbbb", "name": "B"}]
    r = TestClient(app).post("/api/chat", json={"message": "gst?", "agent": "accountant"}, headers=H("SUPERADMIN", companies=comps))
    assert r.status_code == 409 and "one company at a time" in r.json()["detail"]


# ---------- iframe headers and /workspace ----------
def test_frame_headers(monkeypatch):
    from app.main import app

    c = TestClient(app)
    r = c.get("/health")
    assert "X-Frame-Options" not in r.headers and r.headers["Content-Security-Policy"].endswith("frame-ancestors 'self' https://autorocket.in https://www.autorocket.in")
    monkeypatch.setenv("FRAME_ANCESTORS", "https://app.autorocket.in, http://localhost:3000, javascript:alert(1), *, https://evil.com/path, https://a b.com")
    get_settings.cache_clear()
    csp = c.get("/health").headers["Content-Security-Policy"]
    assert csp.endswith("frame-ancestors 'self' https://autorocket.in https://www.autorocket.in https://app.autorocket.in http://localhost:3000")
    assert "evil" not in csp and "javascript" not in csp and " * " not in csp


def test_workspace_route_serves_index_without_auth():
    from app.main import app

    c = TestClient(app)
    index = c.get("/").text
    for path in ("/workspace/cfo", "/workspace/cfo?token=abc", "/workspace"):
        r = c.get(path)
        assert r.status_code == 200 and r.text == index and "agentGrid" in r.text


# ---------- Tally company scoping in the SQL guard ----------
TID = "cmrg8e3t7abc123"
CA = Catalog(Principal("u1", TID, "SUPERADMIN"))
Q = 'SELECT count(*) FROM "TallyVoucher"'


def test_tally_company_limited_sql_is_restricted():
    r = guard(Q, CA, TID, 500, ("comp-1", "comp-2"))
    assert '"companyId" IN (\'comp-1\', \'comp-2\')' in r.sql and f"'{TID}'" in r.sql
    r = guard('SELECT "id" FROM "TallyCompany"', CA, TID, 500, ("comp-1",))
    assert '"id" IN (\'comp-1\')' in r.sql
    assert guard('SELECT "id" FROM "Vendor"', CA, TID, 500, ("comp-1",)).sql.count("comp-1") == 0  # non-Tally tables untouched
    assert "no-companies" not in guard(Q, CA, TID, 500, ()).sql and "IN (NULL)" in guard(Q, CA, TID, 500, ()).sql  # empty list = sees nothing


def test_tally_unlimited_is_unchanged():
    assert guard(Q, CA, TID, 500).sql == guard(Q, CA, TID, 500, None).sql and "companyId\" IN" not in guard(Q, CA, TID, 500).sql


def test_tally_ids_injection_is_rejected():
    for bad in ("x') OR 1=1 --", "a b", "a'b", "short", "x;DROP TABLE y"):
        with pytest.raises(GuardError):
            guard(Q, CA, TID, 500, (bad,))


def test_tally_table_without_company_column_fails_closed_when_limited():
    cat = CA
    no_company = [n for n, t in cat.tables.items() if n.startswith("Tally") and n != "TallyCompany" and "companyId" not in t.all_col_names]
    assert no_company, "expected at least one Tally table that cannot be tied to a company"
    with pytest.raises(GuardError):
        guard(f'SELECT 1 FROM "{no_company[0]}"', cat, TID, 500, ("comp-1",))
    guard(f'SELECT 1 FROM "{no_company[0]}"', cat, TID, 500)  # not limited: fine


def test_no_tally_claim_blocks_tally_tables_but_not_others():
    with pytest.raises(GuardError) as e:
        guard(Q, CA, TID, 500, None, tally_ok=False)
    assert "Tally" in str(e.value)
    guard('SELECT "id" FROM "Vendor"', CA, TID, 500, None, tally_ok=False)


def test_exec_tool_threads_tally_scope_into_guard(monkeypatch):
    import asyncio

    import app.agent as agent

    seen = {}

    async def fake_db(sql, rows, timeout):
        seen["sql"] = sql
        return {"columns": ["n"], "rows": [[1]], "row_count": 1, "truncated": False}

    monkeypatch.setattr(agent, "run_read_only", fake_db)
    p = Principal("u", TID, "SUPERADMIN", tally_pages=("pl",), tally_company_ids=("comp-9",))
    text, err = asyncio.run(agent._exec_tool(p, "run_sql", {"sql": Q}, {}, "", None))
    assert not err and "comp-9" in seen["sql"]
    p2 = Principal("u", TID, "SUPERADMIN")  # no tally claim at all
    text, err = asyncio.run(agent._exec_tool(p2, "run_sql", {"sql": Q}, {}, "", None))
    assert err and "Tally" in text
