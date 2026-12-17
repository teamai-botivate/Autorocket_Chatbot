"""Merge the per-agent research files into data/agents/<key>.json and the eval set.

Usage: python tools_merge_agents.py <research_dir>
Validates every table name against data/autorocket_schema.json and every endpoint key against data/app_endpoints.json.
"""
import json
import sys
from pathlib import Path

root = Path(__file__).parent
schema = json.loads((root / "data" / "autorocket_schema.json").read_text(encoding="utf-8"))["tables"]
eps = {e["key"] for e in json.loads((root / "data" / "app_endpoints.json").read_text(encoding="utf-8"))}
src = Path(sys.argv[1])
(root / "data" / "agents").mkdir(exist_ok=True)
qpath = root / "eval" / "questions.jsonl"
base_q = [l for l in qpath.read_text(encoding="utf-8").splitlines() if l.strip() and '"agent"' not in l]
agent_q = []
for f in sorted(src.glob("*.json")):
    j = json.loads(f.read_text(encoding="utf-8"))
    k = j["key"]
    bad_t = [t for t in j.get("domain_tables", []) if t not in schema]
    bad_e = [e for e in j.get("screen_endpoints", []) if e not in eps]
    j["domain_tables"] = [t for t in j.get("domain_tables", []) if t in schema]
    j["screen_endpoints"] = [e for e in j.get("screen_endpoints", []) if e in eps]
    for q in j.pop("eval_questions", []):
        q["agent"] = k
        agent_q.append(json.dumps(q, ensure_ascii=False))
    (root / "data" / "agents" / f"{k}.json").write_text(json.dumps(j, ensure_ascii=False, indent=1), encoding="utf-8")
    print(k, "tables", len(j["domain_tables"]), "endpoints", len(j["screen_endpoints"]), "kpis", len(j.get("kpis", [])), "| dropped unknown tables:", bad_t, "endpoints:", bad_e)
qpath.write_text("\n".join(base_q + agent_q) + "\n", encoding="utf-8")
print("eval questions:", len(base_q) + len(agent_q))
