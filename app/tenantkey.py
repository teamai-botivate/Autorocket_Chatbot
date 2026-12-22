"""The company's own AI key, exactly like AI Boardroom: AutoRocket OS stores ONE key per company in Tenant."openaiApiKey"
(set on the OS Company Profile screen; a key starting with sk-ant- is a Claude key, anything else is OpenAI).
It is read with a dedicated read-only query: never through the model/SQL tool, never logged, never sent to the browser."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from .config import get_settings
from .db import fetch_one_read_only
from .guard import TENANT_RE

log = logging.getLogger("chatbot.tenantkey")
_TTL, _TTL_NONE, _MAX = 300.0, 60.0, 500
_cache: dict[str, tuple[float, "TenantKey | None"]] = {}


class TenantKeyUnavailable(Exception):
    """The company key could not be read right now (database problem): do not fall back to another key."""


@dataclass(frozen=True)
class TenantKey:
    provider: str  # "anthropic" | "openai"
    key: str = field(repr=False)

    def __repr__(self) -> str:  # never show the key
        return f"TenantKey(provider={self.provider!r}, key=***)"


def _parse(raw: object) -> TenantKey | None:
    k = str(raw or "").strip()
    if len(k) < 20 or any(c.isspace() for c in k):
        return None
    return TenantKey("anthropic" if k.startswith("sk-ant-") else "openai", k)


def invalidate(tenant_id: str | None = None) -> None:
    if tenant_id is None:
        _cache.clear()
    else:
        _cache.pop(tenant_id, None)


async def resolve(tenant_id: str) -> TenantKey | None:
    if not TENANT_RE.match(tenant_id or "") or not get_settings().database_url:
        return None
    now = time.time()
    hit = _cache.get(tenant_id)
    if hit and hit[0] > now:
        return hit[1]
    tk: TenantKey | None = None
    try:
        row = await fetch_one_read_only('SELECT "openaiApiKey" FROM "Tenant" WHERE "id" = %s', (tenant_id,))
        tk = _parse(row[0]) if row else None
    except Exception as e:  # noqa: BLE001 - class name only: never the query parameters or the key
        log.warning("tenant key lookup failed (%s)", type(e).__name__)
        raise TenantKeyUnavailable() from None
    if len(_cache) >= _MAX:
        _cache.clear()
    _cache[tenant_id] = (now + (_TTL if tk else _TTL_NONE), tk)
    return tk
