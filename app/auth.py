"""Auth. The chat accepts the same short-lived JWT as AutoRocket's /auth/boardroom-token (HS256, shared JWT_SECRET).
Demo mode: the server signs in ONCE as one configured AutoRocket user (env) and hands that token to the page.
Nothing here ever writes to AutoRocket: login + two GETs only."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import re
import time
from dataclasses import dataclass

import httpx
import jwt

from .config import get_settings
from .guard import TENANT_RE
from .policy import ADMIN_ROLES, Principal


class AuthError(Exception):
    pass


def _companies(comps: object, home: str, role: str = "") -> tuple[tuple[str, str], ...]:
    """The organisation's companies of an "All Companies" token: 2..10 distinct valid ids, the home company among them, else ignored."""
    if not isinstance(comps, list) or role.upper() not in ADMIN_ROLES:  # AutoRocket OS only issues this to ADMIN/SUPERADMIN; a plain user never gets an organisation view
        return ()
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for x in comps:
        if not isinstance(x, dict):
            continue
        cid = x.get("id")
        if not isinstance(cid, str) or not TENANT_RE.match(cid) or cid in seen:
            continue
        name = "".join(ch for ch in str(x.get("name") or "") if ch.isprintable() and ch not in "\r\n").strip()[:80] or cid
        seen.add(cid)
        out.append((cid, name))
        if len(out) >= 10:
            break
    return tuple(out) if len(out) >= 2 and home in seen else ()


def verify_token(token: str) -> Principal:
    s = get_settings()
    if not s.jwt_secret:
        raise AuthError("Server is not configured (JWT_SECRET).")
    try:
        c = jwt.decode(token, s.jwt_secret, algorithms=["HS256"], options={"require": ["exp"]})
    except jwt.PyJWTError:
        raise AuthError("Invalid or expired token.") from None
    uid = str(c.get("userId") or c.get("sub") or "")
    tid = str(c.get("tenantId") or "")
    role = str(c.get("role") or "USER").upper()
    if not uid or not tid:
        raise AuthError("Token has no user or company.")
    agents = c.get("agents")
    agents = tuple(sorted({a.strip().lower() for a in agents if isinstance(a, str) and a.strip()})) if isinstance(agents, list) else None
    comps = _companies(c.get("companies"), tid, role)
    pages = ids = None
    t = c.get("tally")
    if isinstance(t, dict) and isinstance(t.get("pages"), list):
        pages = tuple(p for p in t["pages"] if isinstance(p, str))
        cid = t.get("companyIds")
        ids = tuple(x for x in cid if isinstance(x, str)) if isinstance(cid, list) else None
    return Principal(user_id=uid, tenant_id=tid, role=role, name=str(c.get("name") or "")[:80],
                     agents=agents, multi_company=bool(comps), companies=comps, tally_pages=pages, tally_company_ids=ids)


def same_key(given: str, expected: str) -> bool:
    h = lambda x: hashlib.sha256(x.encode()).digest()  # noqa: E731
    return hmac.compare_digest(h(given), h(expected))


@dataclass
class _Sess:
    token: str
    exp: float
    company: str
    access: str = ""  # AutoRocket access token: stays on the server, never sent to the browser
    access_exp: float = 0.0  # when the AutoRocket access token itself stops working (it can expire before the chat token)


_cached: _Sess | None = None
_lock = asyncio.Lock()


def _exp_of(tok: str) -> float:
    try:
        return float(jwt.decode(tok, options={"verify_signature": False}).get("exp"))
    except Exception:
        return time.time() + 20 * 60


def _access_exp(tok: str) -> float:
    """The AutoRocket access token usually lives shorter than the chat token; if its expiry is unreadable assume 10 minutes."""
    try:
        return float(jwt.decode(tok, options={"verify_signature": False}).get("exp"))
    except Exception:
        return time.time() + 10 * 60


def _find_token(body: dict) -> str:
    for src in (body, body.get("data") if isinstance(body.get("data"), dict) else {}):
        for k in ("token", "boardroomToken", "accessToken"):
            v = src.get(k)
            if isinstance(v, str) and v.count(".") == 2:
                return v
    return ""


async def _sign_in() -> _Sess:
    s = get_settings()
    async with httpx.AsyncClient(timeout=25) as c:
        r = await c.post(f"{s.autorocket_api_url}/auth/login", json={"loginMethod": "mobile", "mobile": s.demo_mobile, "password": s.demo_password})
        if r.status_code >= 400:
            raise AuthError(f"AutoRocket login failed ({r.status_code})")
        access = ""
        for h in r.headers.get_list("set-cookie"):
            m = re.match(r"\s*accessToken=([^;]+)", h)
            if m:
                access = m.group(1)
        if not access:
            raise AuthError("AutoRocket login returned no session")
        hdr = {"Authorization": f"Bearer {access}"}
        tr = await c.get(f"{s.autorocket_api_url}/auth/boardroom-token", headers=hdr)  # read-only GET
        tok = _find_token(tr.json() if tr.status_code == 200 else {})
        if not tok:
            raise AuthError(f"Could not get chat token ({tr.status_code})")
        company = ""
        try:
            cr = await c.get(f"{s.autorocket_api_url}/company-profile", headers=hdr)
            d = cr.json().get("data") or {}
            company = str(d.get("name") or "")[:120]
        except Exception:
            pass
    return _Sess(tok, _exp_of(tok), company, access, _access_exp(access))


async def demo_session() -> _Sess:
    global _cached
    async with _lock:
        if _cached and min(_cached.exp, _cached.access_exp or _cached.exp) - time.time() > 120:
            return _cached
        _cached = await _sign_in()
        return _cached


async def access_token_for(user_id: str) -> str:
    """AutoRocket access token, only for the demo user's own session (so the screen APIs run as that user)."""
    s = get_settings()
    if not s.demo_mobile or not s.demo_password:
        return ""
    try:
        sess = await demo_session()
        return sess.access if verify_token(sess.token).user_id == user_id else ""
    except Exception:
        return ""


_names: dict[str, tuple[float, str]] = {}


async def company_name(bearer: str, tenant_id: str) -> str:
    """Display name of the user's company for a handoff login (one read-only GET, cached 10 minutes, best effort)."""
    hit = _names.get(tenant_id)
    if hit and hit[0] > time.time():
        return hit[1]
    name = ""
    try:
        async with httpx.AsyncClient(timeout=8) as c:
            r = await c.get(f"{get_settings().autorocket_api_url}/company-profile", headers={"Authorization": f"Bearer {bearer}"})
            if r.status_code == 200:
                name = str((r.json().get("data") or {}).get("name") or "")[:120]
    except Exception:  # noqa: BLE001
        name = ""
    if len(_names) > 500:
        _names.clear()
    _names[tenant_id] = (time.time() + 600, name)
    return name
