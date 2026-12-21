"""Read-only calls to AutoRocket's OWN dashboard/summary APIs, so answers match the numbers on the app's screens.

Only GET endpoints listed in data/app_endpoints.json can be called, only with their declared query parameters.
The AutoRocket access token stays on the server (never sent to the browser or the model).
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from urllib.parse import urlencode

import httpx

from .config import ROOT, get_settings

MAX_CHARS = 24000
_PATH_OK = re.compile(r"^/[A-Za-z0-9_\-/{}]+$")
_PP_OK = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")
_PH = re.compile(r"\{([A-Za-z0-9_]+)\}")


@lru_cache
def registry() -> dict[str, dict]:
    try:
        raw = json.loads((ROOT / "data" / "app_endpoints.json").read_text(encoding="utf-8"))
    except Exception:
        return {}
    out = {}
    for e in raw:
        if e.get("method", "GET").upper() != "GET" or not _PATH_OK.match(str(e.get("path", ""))):
            continue  # GET only; no path parameters
        out[e["key"]] = e
    return out


def catalog_text(allowed: "frozenset[str] | None" = None) -> str:
    """Compact catalog for the system prompt (optionally only an agent's endpoints)."""
    lines = []
    for k, e in sorted(registry().items()):
        if allowed is not None and k not in allowed:
            continue
        params = "; ".join(f"{p['name']}{'*' if p.get('required') else ''}: {str(p.get('desc',''))[:70]}" for p in e.get("params", []))
        pp = _PH.findall(e["path"])
        lines.append(f"{k} — {e.get('title','')}. Use for: {str(e.get('use_when',''))[:140]} Params: {params or 'none'}" + (f" Path params: {pp}" if pp else ""))
    return "\n".join(lines)


def describe(keys: list[str], allowed: "frozenset[str] | None" = None) -> str:
    out = []
    for k in keys[:4]:
        e = registry().get(str(k))
        if not e or (allowed is not None and str(k) not in allowed):
            out.append(f"## {k}\nUnknown endpoint.")
            continue
        ps = "\n".join(f"- {p['name']} ({p.get('type','string')}{', required' if p.get('required') else ''}): {p.get('desc','')}" for p in e.get("params", [])) or "- none"
        out.append(f"## {k} — {e.get('title','')}\nRules (same logic as the screen): {e.get('definitions','')}\nRole access: {e.get('role_access','')}\nParams:\n{ps}\nResponse: {e.get('response_hint','')}")
    return "\n\n".join(out)


def _trim(v, depth=0):
    """Keep headline stats intact; long row lists are cut to a sample with the real total noted."""
    if isinstance(v, list):
        keep = 6 if depth <= 3 else 4
        items = [_trim(x, depth + 1) for x in v[:keep]]
        if len(v) > keep:
            items.append({"_note": f"{len(v)} items in total, showing the first {keep}"})
        return items
    if isinstance(v, dict):
        return {k: _trim(x, depth + 1) for k, x in list(v.items())[:60]}
    if isinstance(v, str) and len(v) > 160:
        return v[:160] + "…"
    return v


class AppApiError(Exception):
    pass


async def call(key: str, params: dict, access_token: str, allowed: "frozenset[str] | None" = None, path_params: dict | None = None, org_all: bool = False) -> tuple[str, str]:
    """Returns (json text for the model, path used). Raises AppApiError with a model-safe message."""
    e = registry().get(key)
    if not e or (allowed is not None and key not in allowed):
        raise AppApiError("Unknown endpoint key. Use one from the AutoRocket screens catalog.")
    if not access_token:
        raise AppApiError("Screen APIs are not available for this session; use SQL instead.")
    declared = {p["name"] for p in e.get("params", []) if p.get("in", "query") == "query"}
    q = {}
    for k, v in (params or {}).items():
        if k not in declared:
            raise AppApiError(f"Parameter '{k}' is not accepted by {key}. Allowed: {sorted(declared)}")
        if v is None or v == "":
            continue
        if isinstance(v, (dict, list)):
            raise AppApiError(f"Parameter '{k}' must be a plain value.")
        q[k] = str(v)[:200]
    missing = [p["name"] for p in e.get("params", []) if p.get("required") and p["name"] not in q]
    if missing:
        raise AppApiError(f"Missing required parameter(s): {missing}")
    path = e["path"]
    for name in _PH.findall(path):
        v = str((path_params or {}).get(name, ""))
        if not _PP_OK.match(v):
            raise AppApiError(f"Path parameter '{name}' is required (letters, digits, - and _ only).")
        path = path.replace("{" + name + "}", v)
    s = get_settings()
    url = s.autorocket_api_url + path + ("?" + urlencode(q) if q else "")
    try:
        async with httpx.AsyncClient(timeout=25, follow_redirects=False) as c:
            hdr = {"Authorization": f"Bearer {access_token}", "Accept": "application/json"}
            if org_all:  # "All Companies": AutoRocket returns the merged data of the organisation's companies (GET only)
                hdr["X-Org-View-Mode"] = "all"
            r = await c.get(url, headers=hdr)
    except httpx.HTTPError:
        raise AppApiError("The AutoRocket screen API did not respond; use SQL instead.") from None
    if r.status_code in (401, 403):
        raise AppApiError("Not allowed to view this screen data with the current role.")
    if r.status_code >= 400:
        msg = ""
        try:
            msg = str(r.json().get("message", ""))[:160]
        except Exception:
            pass
        raise AppApiError(f"The screen API returned {r.status_code}. {msg}")
    try:
        text = json.dumps(_trim(r.json()), ensure_ascii=False, separators=(",", ":"))
    except Exception:
        text = r.text
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS] + '..."(truncated)'
    return text, e["path"]  # template path (ids are not shown)
