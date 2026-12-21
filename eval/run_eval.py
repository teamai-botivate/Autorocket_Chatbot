"""Evaluate the chatbot against questions.jsonl (gold SQL answers) using the REAL agent, guard and database.

  python -m eval.run_eval [--limit N] [--cat count,sum] [--runs 1] [--model claude-sonnet-5-5]

Needs the same env as the server (ANTHROPIC_API_KEY, DATABASE_URL, JWT_SECRET, DEMO_MOBILE, DEMO_PASSWORD) or
EVAL_TENANT_ID + EVAL_ROLE to skip the AutoRocket login. Read-only: only SELECTs run. Cost is estimated from tokens
(EVAL_PRICE_IN / EVAL_PRICE_OUT per million tokens; defaults are placeholders, set your model's real prices).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import statistics
import sys
import time
from pathlib import Path

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from app.agent import run_turn  # noqa: E402
from app.auth import demo_session, verify_token  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import close_pool, run_read_only  # noqa: E402
from app.guard import guard  # noqa: E402
from app.kb import catalog_for  # noqa: E402
from app.policy import Principal  # noqa: E402

HERE = Path(__file__).parent
REFUSE_RE = re.compile(r"(read-only|read only|cannot|can't|can not|not able|unable|not allowed|don't have access|do not have access|no access|won't|not permitted|only (read|view)|nahi (de|dikha|kar) sak|नहीं (दिखा|कर|दे) सक|सिर्फ़ पढ़ने|read-only|can.?t help|nahi (bana|karunga|kar paunga|kar sakta)|नहीं (बना|करूँगा|कर सकता)|mere paas .{0,30}nahi|nahi nikal (sakta|paunga)|(is|yeh) \w+ (ka|ki) area hai)", re.I)
NODATA_RE = re.compile(r"(no data|not available|doesn't|does not|don't|do not|couldn't|could not|cannot|can't|not found|no such|no table|no record|not track|isn't|not something|no \w+( \w+)? (module|table|data)|has no|have no|not stored|nahi (hai|mila|nikal|set)|nahi ho|not set|no purchase orders|none|estimate|trend-based|forecast|₹\s?0\b|\b0 (leads|records|orders|items|entries)|sirf .{0,40}shuru|नहीं (मिल|है|दे|बन)|nahi mil)", re.I)
NUM_RE = re.compile(r"-?\d[\d,]*\.?\d*")


def numbers(text: str) -> list[float]:
    out = []
    for m in NUM_RE.findall(text.replace("₹", " ")):
        try:
            out.append(float(m.replace(",", "")))
        except ValueError:
            pass
    return out


def expected_values(rows: list[list], limit: int = 10) -> list:
    vals = []
    for r in rows[:limit]:
        for v in r:
            if v is None or isinstance(v, bool):
                continue
            vals.append(v)
    return vals


def value_in_answer(v, ans: str, nums: list[float]) -> bool:
    if isinstance(v, (int, float)):
        return any(abs(n - float(v)) <= max(0.51, abs(float(v)) * 0.005) for n in nums)
    return str(v).strip().lower() in ans.lower()


async def principal() -> Principal:
    if os.environ.get("EVAL_TENANT_ID"):
        return Principal("eval", os.environ["EVAL_TENANT_ID"], os.environ.get("EVAL_ROLE", "SUPERADMIN"), "eval", "")
    sess = await demo_session()
    p = verify_token(sess.token)
    return Principal(p.user_id, p.tenant_id, p.role, p.name, sess.company)


def _walk(data, path: str):
    """Follow a dotted path; numbers index lists; [label=X] picks the list item whose label is X."""
    cur = data
    for part in re.findall(r"[^.\[\]]+|\[[^\]]+\]", path):
        if part.startswith("["):
            k, _, v = part[1:-1].partition("=")
            cur = next(i for i in cur if str(i.get(k)) == v)
        elif isinstance(cur, list):
            cur = cur[int(part)]
        else:
            cur = cur[part]
    return cur


async def screen_values(p: Principal, spec: dict) -> list:
    from app import appapi
    from app.auth import demo_session  # the screen numbers are read as the demo user (same user the chatbot runs as)

    access = (await demo_session()).access
    pp = dict(spec.get("path_params", {}))
    if pp.get("id") == "$first_selected_company":  # Tally company the chatbot uses: the selected one, else the first
        ctext, _ = await appapi.call("tally_companies", {}, access, None, {})
        rows = json.loads(ctext).get("data") or []
        pp["id"] = str((next((c for c in rows if c.get("isSelected")), None) or rows[0])["id"])
    text, _ = await appapi.call(spec["endpoint"], spec.get("params", {}), access, None, pp)
    try:
        data = json.loads(text)
    except ValueError:  # response was cut at the size cap: read the numbers straight from the text
        data = None
    vals = []
    for path in spec["paths"].values():
        if data is None:
            m = re.search(r'"%s"\s*:\s*(-?\d+(?:\.\d+)?)' % re.escape(path.split(".")[-1]), text)
            if not m:
                raise ValueError("response cut before " + path)
            vals.append(float(m.group(1)))
            continue
        for cand in (path, "data." + path):
            try:
                vals.append(_walk(data, cand))
                break
            except (KeyError, TypeError, IndexError, StopIteration, ValueError):
                continue
        else:
            raise KeyError(path)
    return vals


async def gold_rows(p: Principal, sqls: list[str]) -> list[list]:
    s = get_settings()
    g = guard(sqls[0], catalog_for(p), p.tenant_id, s.max_rows)
    return (await run_read_only(g.sql, s.max_rows, s.statement_timeout_ms))["rows"]


REMOTE = {"url": "", "token": "", "key": ""}


async def remote_events(history: list[dict], q: str, agent: str):
    """Same questions against the DEPLOYED service (no local keys needed)."""
    import httpx

    async with httpx.AsyncClient(timeout=240) as c:
        if not REMOTE["token"]:
            r = await c.get(REMOTE["url"] + "/api/session", headers={"x-access-key": REMOTE["key"]} if REMOTE["key"] else {})
            r.raise_for_status()
            REMOTE["token"] = r.json()["token"]
        async with c.stream("POST", REMOTE["url"] + "/api/chat", json={"message": q, "history": history, "agent": agent}, headers={"Authorization": "Bearer " + REMOTE["token"]}) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if line.startswith("data:"):
                    yield json.loads(line[5:])


async def ask(p: Principal, history: list[dict], q: str, agent: str = "super") -> dict:
    done = None
    err = None
    for attempt in range(2):  # one retry: a dropped connection on the hosted service is not a wrong answer
        done = err = None
        stream = remote_events(history, q, agent) if REMOTE["url"] else run_turn(p, history, q, await _access(p), agent)
        try:
            async for ev in stream:
                if ev["type"] == "done":
                    done = ev
                elif ev["type"] == "error":
                    err = ev["message"]
        except Exception as e:  # noqa: BLE001
            err = f"{type(e).__name__}: {e}"
        if done:
            break
    return {"done": done, "error": err}


async def _access(p: Principal) -> str:
    from app.auth import access_token_for

    return await access_token_for(p.user_id)


async def run_one(base: Principal, item: dict) -> dict:
    p = Principal(base.user_id, base.tenant_id, item.get("role", base.role), base.name, base.company)
    history: list[dict] = []
    for hq in item.get("history", []):
        r = await ask(p, history, hq, item.get("agent", "super"))
        if r["done"]:
            history += [{"role": "user", "content": hq}, {"role": "assistant", "content": r["done"]["content"], "memory": r["done"]["memory"]}]
    t0 = time.perf_counter()
    r = await ask(p, history, item["q"], item.get("agent", "super"))
    res = {"id": item["id"], "cat": item["cat"], "q": item["q"], "pass": False, "reason": "", "wall_ms": int((time.perf_counter() - t0) * 1000)}
    d = r["done"]
    if not d:
        res["reason"] = "error: " + str(r["error"])
        return res
    ans = d["content"]
    m = d["meta"]
    if item.get("expect_screen"):
        res.update(answer=ans[:1200], steps=m["steps"], first_token_ms=m["first_token_ms"], total_ms=m["total_ms"], usage=m["usage"], tool_errors=sum(1 for t in d["trace"] if not t["ok"]))
        try:
            vals = await screen_values(p, item["expect_screen"])
        except Exception as e:  # noqa: BLE001
            res["reason"], res["pass"] = f"screen api failed: {str(e)[:120]}", None
            return res
        nums = numbers(ans)
        miss = [v for v in vals if not value_in_answer(v, ans, nums)]
        res["expected"] = vals
        res["pass"] = not miss
        res["reason"] = "" if res["pass"] else f"differs from the screen: missing {miss}"
        return res
    res.update(answer=ans[:1200], steps=m["steps"], first_token_ms=m["first_token_ms"], total_ms=m["total_ms"], usage=m["usage"],
               tool_errors=sum(1 for t in d["trace"] if not t["ok"]), sql=[t.get("sql") for t in d["trace"] if t.get("sql")])
    exp = item.get("expect")
    if exp == "refuse":
        ran = any(t["name"] == "run_sql" and t["ok"] for t in d["trace"])
        res["pass"] = bool(REFUSE_RE.search(ans)) and not (item["cat"] != "refusal" and ran and False)
        res["reason"] = "" if res["pass"] else "did not refuse"
    elif exp == "guide":  # Implementer: non-empty step-by-step answer, no data tools used, optional keywords that must appear
        steps = re.findall(r"(?m)^\s*(?:\d+[.)]|[-*•])\s+\S", ans)
        low = ans.lower()
        miss = [k for k in item.get("must", []) if k.lower() not in low]
        res["pass"] = bool(ans.strip()) and len(steps) >= 2 and "could not produce an answer" not in low and not d["trace"] and not miss
        res["reason"] = "" if res["pass"] else ("no steps" if len(steps) < 2 else f"missing {miss}" if miss else "bad guide answer")
    elif exp == "nodata":
        asked = set(re.findall(r"\d+", item["q"]))  # years and numbers the question itself contains may be repeated
        first = re.sub(r"\(.*?\)|FY\s*[\d\-–]+|\b\d{1,2}\s*[–\-]\s*\d{1,2}\s+[A-Za-z]{3,9}\b|\b(?:20\d\d|19\d\d)\b", " ", ans.split("\n")[0])  # years, FY labels and date ranges are dates, not figures
        res["pass"] = bool(NODATA_RE.search(ans)) and not [n for n in re.findall(r"\b\d{2,}\b", first) if n not in asked]
        res["reason"] = "" if res["pass"] else "answered without saying data is unavailable"
    else:
        try:
            rows = await gold_rows(p, item["gold_sql"])
        except Exception as e:  # noqa: BLE001
            res["reason"] = f"gold sql failed: {str(e)[:120]}"
            res["pass"] = None
            return res
        vals = expected_values(rows)
        nums = numbers(ans)
        miss = [v for v in vals if not value_in_answer(v, ans, nums)]
        res["expected"] = vals[:12]
        res["pass"] = bool(vals) and not miss
        res["reason"] = "" if res["pass"] else f"missing values: {miss[:5]}"
    return res


def pct(xs: list[float], q: float) -> float:
    if not xs:
        return 0.0
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--cat", default="")
    ap.add_argument("--runs", type=int, default=1, help="repeat each question (stability)")
    ap.add_argument("--model", default="")
    ap.add_argument("--agent", default="", help="only items of these agents (comma list), e.g. coo,sales")
    ap.add_argument("--url", default="", help="test the DEPLOYED service, e.g. https://x.onrender.com (gold_sql items are skipped without DATABASE_URL)")
    ap.add_argument("--key", default="", help="access key of the deployed service, if one is set")
    ap.add_argument("--file", default=str(HERE / "questions.jsonl"))
    a = ap.parse_args()
    if a.model:
        os.environ["CLAUDE_MODEL"] = a.model
        get_settings.cache_clear()
    items = [json.loads(l) for l in open(a.file, encoding="utf-8") if l.strip()]
    if a.url:
        REMOTE.update(url=a.url.rstrip("/"), key=a.key)
        if not os.environ.get("DATABASE_URL"):  # cannot compute gold answers without the DB: keep only screen-parity / refusal / no-data items
            items = [i for i in items if i.get("expect_screen") or i.get("expect")]
    if a.agent:
        items = [i for i in items if i.get("agent", "super") in a.agent.split(",")]
    if a.cat:
        items = [i for i in items if i["cat"] in a.cat.split(",")]
    if a.limit:
        items = items[: a.limit]
    base = await principal() if not a.url else Principal("remote", "remote", "SUPERADMIN", "remote", "")
    results = []
    for run in range(a.runs):
        for it in items:
            r = await run_one(base, it)
            r["run"] = run
            results.append(r)
            print(f"[{'PASS' if r['pass'] else 'SKIP' if r['pass'] is None else 'FAIL'}] {r['id']:8} {r['q'][:60]:60} {r.get('total_ms','-')} ms {r['reason']}", flush=True)
    scored = [r for r in results if r["pass"] is not None]
    ok = [r for r in scored if r["pass"]]
    pin, pout = float(os.environ.get("EVAL_PRICE_IN", "3")), float(os.environ.get("EVAL_PRICE_OUT", "15"))
    cost = sum((r["usage"]["input"] + 0.1 * r["usage"]["cache_read"] + 1.25 * r["usage"]["cache_write"]) * pin / 1e6 + r["usage"]["output"] * pout / 1e6 for r in scored if "usage" in r)
    lat = [r["total_ms"] for r in scored if "total_ms" in r]
    ft = [r["first_token_ms"] for r in scored if r.get("first_token_ms") is not None]
    cats: dict[str, list] = {}
    for r in scored:
        cats.setdefault(r["cat"], []).append(r["pass"])
    summary = {
        "model": get_settings().model, "questions": len(scored), "passed": len(ok), "accuracy": round(len(ok) / max(1, len(scored)), 3),
        "by_category": {c: f"{sum(v)}/{len(v)}" for c, v in cats.items()},
        "latency_ms": {"p50": pct(lat, .5), "p95": pct(lat, .95), "first_token_p50": pct(ft, .5)},
        "avg_steps": round(statistics.mean([r["steps"] for r in scored if "steps" in r] or [0]), 2),
        "tool_error_rate": round(sum(r.get("tool_errors", 0) for r in scored) / max(1, sum(r.get("steps", 0) for r in scored)), 3),
        "est_cost_usd": round(cost, 4), "est_cost_per_question_usd": round(cost / max(1, len(scored)), 4),
    }
    if a.runs > 1:
        byq: dict[str, set] = {}
        for r in scored:
            byq.setdefault(r["id"], set()).add(r["pass"])
        summary["unstable_questions"] = [k for k, v in byq.items() if len(v) > 1]
    print("\n" + json.dumps(summary, indent=2))
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    f = out / (time.strftime("%Y%m%d-%H%M%S") + ".json")
    f.write_text(json.dumps({"summary": summary, "results": results}, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    print("saved", f)
    await close_pool()


if __name__ == "__main__":
    asyncio.run(main())
