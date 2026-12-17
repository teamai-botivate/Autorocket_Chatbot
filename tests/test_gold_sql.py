"""Every gold SQL in the eval set must pass the guard (valid tables/columns syntax-wise) for an admin."""
import json
from pathlib import Path

import pytest

from app.guard import guard
from app.kb import Catalog
from app.policy import Principal

CAT = Catalog(Principal("u", "tenant12345", "SUPERADMIN"))
ITEMS = [json.loads(l) for l in (Path(__file__).parent.parent / "eval" / "questions.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]


@pytest.mark.parametrize("it", [i for i in ITEMS if i.get("gold_sql")], ids=lambda i: i["id"])
def test_gold_sql_passes_guard_and_columns_exist(it):
    g = guard(it["gold_sql"][0], CAT, "tenant12345", 500)
    assert g.tables


def test_ids_unique():
    ids = [i["id"] for i in ITEMS]
    assert len(ids) == len(set(ids))
