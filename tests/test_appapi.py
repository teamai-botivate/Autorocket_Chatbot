import asyncio

import pytest

from app import appapi


def test_registry_is_clean():
    reg = appapi.registry()
    assert len(reg) >= 100
    for k, e in reg.items():
        assert e["method"] == "GET" and e["path"].startswith("/") and not e["path"].startswith("/api/")
        assert "scrap/types" not in e["path"]
        assert e.get("title") and e.get("definitions") is not None
    assert "cd_dashboard_today_split" in reg
    assert len(appapi.catalog_text()) < 60000


def run(coro):
    return asyncio.run(coro)


def test_call_rejects_unknown_endpoint_param_and_missing_token():
    with pytest.raises(appapi.AppApiError):
        run(appapi.call("nope", {}, "tok"))
    with pytest.raises(appapi.AppApiError):
        run(appapi.call("cd_dashboard_today_split", {"evil": "1"}, "tok"))
    with pytest.raises(appapi.AppApiError):
        run(appapi.call("cd_dashboard_today_split", {}, ""))
    with pytest.raises(appapi.AppApiError):
        run(appapi.call("cd_dashboard_today_split", {"date": {"a": 1}}, "tok"))


def test_trim_keeps_stats_and_samples_lists():
    out = appapi._trim({"data": {"stats": {"total": 368}, "tasks": [{"id": i, "t": "x" * 500} for i in range(100)]}})
    assert out["data"]["stats"] == {"total": 368}
    assert len(out["data"]["tasks"]) == 7 and "100 items" in out["data"]["tasks"][-1]["_note"]
    assert len(out["data"]["tasks"][0]["t"]) <= 161


def test_describe():
    assert "Rules" in appapi.describe(["cd_dashboard_today_split"]) and "Unknown" in appapi.describe(["zzz"])
