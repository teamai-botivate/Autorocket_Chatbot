"""Read-only Postgres access. Every query runs in a READ ONLY transaction with a statement timeout and is rolled back."""
from __future__ import annotations

import asyncio
import datetime as dt
import decimal
import uuid
from typing import Any

from psycopg_pool import AsyncConnectionPool

from .config import get_settings

_pool: AsyncConnectionPool | None = None
_pool_lock = asyncio.Lock()


async def _configure(conn) -> None:
    await conn.set_read_only(True)  # session-level: no write can ever succeed on this connection


async def get_pool() -> AsyncConnectionPool:
    global _pool
    if _pool is not None:
        return _pool
    async with _pool_lock:
        if _pool is None:
            s = get_settings()
            if not s.database_url:
                raise RuntimeError("DATABASE_URL is not set")
            pool = AsyncConnectionPool(
                s.database_url, min_size=0, max_size=6, open=False, configure=_configure, timeout=20,
                kwargs={"prepare_threshold": None, "connect_timeout": 10},
            )
            await pool.open()
            _pool = pool  # published only once it is open
    return _pool


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


def _json_safe(v: Any) -> Any:
    if v is None or isinstance(v, (bool, int, str)):
        return v
    if isinstance(v, float):
        return v if v == v and v not in (float("inf"), float("-inf")) else None
    if isinstance(v, decimal.Decimal):
        f = float(v)
        return int(f) if f.is_integer() and abs(f) < 1e15 else f
    if isinstance(v, (dt.datetime, dt.date, dt.time)):
        return v.isoformat()
    if isinstance(v, dt.timedelta):
        return str(v)
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, (bytes, bytearray, memoryview)):
        return "<binary>"
    if isinstance(v, dict):
        return {str(k): _json_safe(x) for k, x in list(v.items())[:40]}
    if isinstance(v, (list, tuple)):
        return [_json_safe(x) for x in list(v)[:40]]
    return str(v)


async def run_read_only(sql: str, max_rows: int, timeout_ms: int) -> dict:
    """Returns {columns, rows, row_count, truncated}. Raises on DB errors (caller maps them)."""
    pool = await get_pool()
    async with pool.connection() as conn:
        try:
            async with conn.cursor() as cur:
                await cur.execute(f"SET LOCAL statement_timeout = {int(timeout_ms)}")
                await cur.execute("SET LOCAL idle_in_transaction_session_timeout = 30000")
                await cur.execute(sql)
                cols = [d.name for d in (cur.description or [])]
                fetched = await cur.fetchmany(max_rows + 1)
        finally:
            await conn.rollback()
    truncated = len(fetched) > max_rows
    rows = [[_json_safe(v) for v in r] for r in fetched[:max_rows]]
    return {"columns": cols, "rows": rows, "row_count": len(rows), "truncated": truncated}


async def fetch_one_read_only(sql: str, params: tuple = (), timeout_ms: int = 5000) -> tuple | None:
    """One parameterised row from a READ ONLY transaction (used for the company's AI key; never exposed to the model)."""
    pool = await get_pool()
    async with pool.connection() as conn:
        try:
            async with conn.cursor() as cur:
                await cur.execute(f"SET LOCAL statement_timeout = {int(timeout_ms)}")
                await cur.execute(sql, params)
                return await cur.fetchone()
        finally:
            await conn.rollback()
