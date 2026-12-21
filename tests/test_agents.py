import json

from app import agents as A
from app.kb import Catalog
from app.guard import guard, GuardError
from app.policy import Principal
import pytest

ADMIN = Principal("u", "tenant12345678", "SUPERADMIN")
USER = Principal("u", "tenant12345678", "USER")


def test_restrict_narrows_and_never_widens():
    full = Catalog(ADMIN)
    r = full.restrict({"Vendor", "purchase_orders"})
    assert set(r.tables) == {"Vendor", "purchase_orders"}
    assert r.resolve("User") is None
    g = guard('SELECT count(*) FROM purchase_orders', r, "tenant12345678", 500)
    assert "tenant12345678" in g.sql
    with pytest.raises(GuardError):
        guard('SELECT count(*) FROM "User"', r, "tenant12345678", 500)
    # names outside the role's catalog never appear even if an agent lists them
    assert Catalog(USER).restrict({"Payslip", "Vendor"}).resolve("Payslip") is None


def test_via_table_still_scoped_when_parent_not_in_agent_view():
    full = Catalog(ADMIN)
    t = full.resolve("purchase_order_items")
    if t and t.scope == "via":
        r = full.restrict({"purchase_order_items"})
        g = guard("SELECT count(*) FROM purchase_order_items", r, "tenant12345678", 500)
        assert "IN (SELECT" in g.sql and "tenant12345678" in g.sql


def test_role_access_to_agents():
    keys_admin = [a.key for a in A.allowed_for(ADMIN)]
    keys_user = [a.key for a in A.allowed_for(USER)]
    assert "cfo" not in keys_user and "accountant" not in keys_user
    assert set(keys_user) <= set(keys_admin)


def test_all_agents_load_with_valid_scope():
    from app import appapi

    ags = A._load()
    assert set(ags) == set(A.ORDER)
    reg = appapi.registry()
    for k, a in ags.items():
        assert a.persona and a.icon and a.tagline
        if k not in ("super", "implementer"):
            assert a.tables and a.kpis
            assert a.endpoints <= set(reg), (k, a.endpoints - set(reg))
    assert ags["accountant"].sql_roles == frozenset({"SUPERADMIN"})
    assert any("{id}" in e["path"] for e in reg.values())  # tally company-id endpoints present


def test_accountant_sql_only_for_superadmin():
    import app.agent as ag

    acc = A.get_agent("accountant")
    assert ag._agent_catalog(Principal("u", "tenant12345678", "SUPERADMIN"), acc).tables
    assert not ag._agent_catalog(Principal("u", "tenant12345678", "ADMIN"), acc).tables
