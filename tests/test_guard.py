import pytest

from app.guard import GuardError, guard
from app.kb import Catalog
from app.policy import Principal

TID = "cmrg8e3t7abc123"
ADMIN = Principal("u1", TID, "SUPERADMIN")
USER = Principal("u2", TID, "USER")
CA, CU = Catalog(ADMIN), Catalog(USER)


def g(sql, cat=CA, rows=500):
    return guard(sql, cat, TID, rows)


def test_tenant_filter_and_limit_added():
    r = g('SELECT count(*) FROM "purchase_orders" WHERE "status"::text = \'PENDING\'')
    assert f"\"tenantId\" = '{TID}'" in r.sql and "LIMIT 500" in r.sql
    assert r.tables == ["purchase_orders"]


def test_unquoted_and_alias_and_join_are_scoped():
    r = g('SELECT po."poNo", v."name" FROM purchase_orders po JOIN "Vendor" v ON v."id" = po."vendorId"')
    assert r.sql.count(f"'{TID}'") == 2
    assert "AS \"po\"" in r.sql and "AS \"v\"" in r.sql


def test_soft_delete_hidden():
    assert '"deletedAt" IS NULL' in g('SELECT id FROM "User"').sql


@pytest.mark.parametrize("sql", [
    "DELETE FROM \"User\"", "UPDATE \"User\" SET name='x'", "INSERT INTO \"User\"(id) VALUES ('1')",
    "DROP TABLE \"User\"", "SELECT 1; DELETE FROM \"User\"", "SELECT * INTO x FROM \"User\"",
    "SELECT * FROM \"User\" FOR UPDATE", "WITH d AS (DELETE FROM \"User\" RETURNING *) SELECT * FROM d",
    "SELECT pg_sleep(5)", "SELECT set_config('a','b',false)", "SELECT * FROM pg_catalog.pg_user",
    "SELECT * FROM information_schema.tables", "SELECT * FROM public.\"User\"", "SELECT * FROM pg_shadow",
    "SELECT * FROM \"Tenant\"", "SELECT * FROM \"RefreshToken\"", "SELECT current_user", "SELECT version()",
    "SELECT table_to_xml('\"User\"', true, false, '')", "SELECT database_to_xml(true,false,'')", "SELECT schema_to_xml('public',true,false,'')",
    "SELECT ts_rewrite('a'::tsquery,'select 1,2')", "SELECT to_regclass('\"User\"')", "SELECT current_query()", "SELECT user",
    "SELECT current_catalog", "SELECT repeat('a',100000000)", "SELECT query_to_xml('select * from \"User\"',true,false,'')",
    "SELECT * FROM table_to_xml('x',true,false,'')", "SELECT row_security_active('User')", "SELECT obj_description(1)",
    "SELECT has_database_privilege('postgres','CONNECT')", "SELECT cursor_to_xml('c',1,true,false,'')",
    "COPY \"User\" TO '/tmp/x'", "SELECT * FROM dblink('x','y') AS t(a int)", "", "SELECT",
])
def test_rejected(sql):
    with pytest.raises(GuardError):
        g(sql)


def test_secret_columns_not_projected():
    r = g('SELECT * FROM "User" LIMIT 1')
    assert "passwordHash" not in r.sql and "password" not in r.sql.lower()


def test_union_is_scoped_and_wrapped():
    r = g('SELECT "id" FROM "Vendor" UNION ALL SELECT "id" FROM "User"')
    assert r.sql.count(f"'{TID}'") == 2 and r.sql.startswith("SELECT * FROM (")


def test_cte_ok_and_cte_cannot_shadow_real_table():
    assert g('WITH x AS (SELECT "id" FROM "Vendor") SELECT count(*) FROM x').tables == ["Vendor"]
    with pytest.raises(GuardError):
        g('WITH "Vendor" AS (SELECT 1 AS id) SELECT * FROM "Vendor"')


def test_big_limit_is_capped_small_kept():
    assert "LIMIT 500" in g('SELECT id FROM "Vendor" LIMIT 100000').sql
    assert "LIMIT 7" in g('SELECT id FROM "Vendor" LIMIT 7').sql


def test_subquery_in_where_is_scoped():
    r = g('SELECT id FROM "Vendor" WHERE id IN (SELECT "vendorId" FROM purchase_orders)')
    assert r.sql.count(f"'{TID}'") == 2


def test_generate_series_ok():
    g("SELECT d FROM generate_series(1,3) AS d")


def test_user_role_cannot_see_payroll_or_salary_columns():
    with pytest.raises(GuardError):
        g('SELECT * FROM "Payslip"', CU)
    g('SELECT * FROM "Payslip"', CA)


def test_child_table_scoped_via_parent():
    t = CA.resolve("purchase_order_items")
    if t and t.scope == "via":
        r = g('SELECT count(*) FROM purchase_order_items')
        assert "IN (SELECT" in r.sql and TID in r.sql


def test_bad_tenant_id_refused():
    with pytest.raises(GuardError):
        guard('SELECT 1', CA, "x' OR '1'='1", 10)


def test_catalog_hides_platform_tables_and_secrets():
    for bad in ("Tenant", "RefreshToken", "PasswordResetToken", "PlatformAdmin", "Partner", "TallyAgent"):
        assert CA.resolve(bad) is None
    assert CA.resolve("User") and CA.resolve("purchase_orders")
    cols = {c.name for c in CA.resolve("User").cols}
    assert not any("password" in c.lower() or "token" in c.lower() for c in cols)


def test_search_and_describe_text():
    assert any(t.name == "purchase_orders" for t in CA.search("pending purchase orders"))
    d = CA.describe(["purchase_orders", "nope"])
    assert '"poNo"' in d and "Not available" in d
    assert len(CA.index_text()) < 60000


def test_common_functions_still_work():
    g("SELECT date_trunc('month', \"createdAt\" AT TIME ZONE 'Asia/Kolkata') AS m, count(*), sum(\"totalAmount\"), round(avg(\"totalAmount\"),2), "
      "coalesce(max(\"poNo\"),'') , to_char(min(\"createdAt\"),'YYYY-MM') FROM purchase_orders GROUP BY 1")
    g("SELECT \"name\", row_number() OVER (ORDER BY \"createdAt\") rn, lower(\"name\"), left(\"name\", 3), string_agg(\"name\", ',') FROM \"Vendor\" GROUP BY \"name\", \"createdAt\"")
    g("SELECT extract(year from \"createdAt\"), now(), current_date, age(now(), \"createdAt\") FROM \"Vendor\"")
