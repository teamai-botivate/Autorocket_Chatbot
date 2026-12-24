"""FastAPI app: static UI + /api/session + /api/chat (SSE). Stateless and read-only: nothing is written to any database."""
from __future__ import annotations

import asyncio
import dataclasses
import json
import logging
import hashlib
import mimetypes
import re
import sys
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

from . import agents as agents_mod
from . import agent as agent_mod
from .agent import run_turn
from .auth import AuthError, access_token_for, company_name, demo_session, same_key, verify_token
from .config import ROOT, get_settings
from .db import close_pool
from .kb import catalog_for
from . import reports as reports_mod
from . import tenantkey
from . import voice as voice_mod
from .policy import Principal, access_summary

if sys.platform == "win32":  # psycopg async needs the selector loop (local runs on Windows only)
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

log = logging.getLogger("chatbot")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    s = get_settings()
    for k, v in (("ANTHROPIC_API_KEY", s.anthropic_api_key), ("DATABASE_URL", s.database_url), ("JWT_SECRET", s.jwt_secret)):
        if not v:
            log.warning("%s is not set", k)
    yield
    await close_pool()


app = FastAPI(title="AutoRocket AI Chatbot", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
_s = get_settings()
if _s.cors_origin:
    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in _s.cors_origin.split(",") if o.strip()], allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type", "x-access-key"])


# the AutoRocket OS website (opens this chat in an iframe, like AI Boardroom); FRAME_ANCESTORS can add more
DEFAULT_FRAME_ORIGINS = ("https://autorocket.in", "https://www.autorocket.in")
_ORIGIN_RE = re.compile(r"^https?://[A-Za-z0-9.-]+(:\d+)?$")


DEFAULT_IMAGE_HOSTS = ("autorocket-bucket.s3.ap-south-1.amazonaws.com",)  # where AutoRocket keeps attendance selfies; IMAGE_HOSTS adds more
_HOST_RE = re.compile(r"^[A-Za-z0-9.-]+$")


def _img_src() -> str:
    """'self' + data: + ONLY the image hosts we trust (attendance selfie bucket): the chat can show those photos, never images from anywhere else."""
    extra = [h.strip().lower() for h in get_settings().image_hosts.split(",")]
    hosts = [h for h in dict.fromkeys([*DEFAULT_IMAGE_HOSTS, *extra]) if h and _HOST_RE.match(h)]
    return " ".join(["'self'", "data:", *[f"https://{h}" for h in hosts]])


def _frame_ancestors() -> str:
    """'self' plus the AutoRocket OS origins from FRAME_ANCESTORS (comma separated; anything that is not a plain origin is ignored)."""
    extra = [o.strip().rstrip("/") for o in get_settings().frame_ancestors.split(",")]
    return " ".join(["'self'", *dict.fromkeys(o for o in [*DEFAULT_FRAME_ORIGINS, *extra] if _ORIGIN_RE.match(o))])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    ct = resp.headers.get("content-type", "")
    if request.method == "GET" and "Cache-Control" not in resp.headers and (ct.startswith(("text/css", "text/html")) or "javascript" in ct):
        resp.headers["Cache-Control"] = "no-cache"  # revalidate every time (304 when unchanged)
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Permissions-Policy"] = "microphone=(self), camera=(), geolocation=()"
    # AutoRocket OS opens this page in an iframe (like AI Boardroom): framing is limited by CSP frame-ancestors, not X-Frame-Options
    resp.headers["Content-Security-Policy"] = f"default-src 'self'; img-src {_img_src()}; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors {_frame_ancestors()}"
    return resp


# ---- tiny in-memory rate limit (per user per minute) ---------------------------------------------------------------
_hits: dict[str, deque] = defaultdict(deque)


def _limit(key: str, per_min: int) -> None:
    now = time.time()
    q = _hits[key]
    while q and now - q[0] > 60:
        q.popleft()
    if len(_hits) > 5000:  # prune idle keys
        for k in [k for k, v in _hits.items() if not v]:
            del _hits[k]
    if len(q) >= per_min:
        raise HTTPException(429, "Too many requests. Please wait a moment.")
    q.append(now)


def _principal(authorization: str | None) -> Principal:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Sign-in required")
    try:
        return verify_token(authorization[7:].strip())
    except AuthError as e:
        raise HTTPException(401, str(e)) from None


# ---- request guard: sign-in and size are checked BEFORE a (possibly huge) body is read or parsed ---------------------------
_BODY_LIMITS = {"/api/chat": 75 * 1024 * 1024, "/api/transcribe": 13 * 1024 * 1024, "/api/export/pdf": 2 * 1024 * 1024}  # chat: 4 files of 50 MB total as base64 plus text; voice: 12 MB audio


class _TooLarge(Exception):
    pass


class BodyGuard:
    """Pure ASGI middleware: for the two POST endpoints that take big bodies, answer 401 without reading the body when the token is
    missing or invalid, 413 when Content-Length (or the bytes actually streamed) exceed the limit. Nothing is parsed or buffered first."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        lim = _BODY_LIMITS.get(scope.get("path")) if scope.get("type") == "http" and scope.get("method") == "POST" else None
        if lim is None:
            return await self.app(scope, receive, send)
        hdr = {k.lower(): v for k, v in scope.get("headers", [])}
        try:
            _principal(hdr.get(b"authorization", b"").decode("latin-1") or None)
        except HTTPException as e:
            return await self._reply(send, e.status_code, str(e.detail))
        cl = hdr.get(b"content-length", b"")
        if cl.isdigit() and int(cl) > lim:
            return await self._reply(send, 413, "The request is too large.")
        seen, started = 0, False

        async def limited():
            nonlocal seen
            msg = await receive()
            if msg.get("type") == "http.request":
                seen += len(msg.get("body", b""))
                if seen > lim:
                    raise _TooLarge()
            return msg

        async def watch(msg):
            nonlocal started
            if msg.get("type") == "http.response.start":
                started = True
            await send(msg)

        try:
            await self.app(scope, limited, watch)
        except _TooLarge:
            if not started:
                await self._reply(send, 413, "The request is too large.")

    @staticmethod
    async def _reply(send, status, detail):
        body = json.dumps({"detail": detail}).encode()
        await send({"type": "http.response.start", "status": status, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


class _MaskToken(logging.Filter):
    """The handoff URL carries ?token=<JWT>: never write it to the access log."""

    def filter(self, record):
        try:
            record.args = tuple(re.sub(r"token=[^&\s\"]+", "token=***", a) if isinstance(a, str) else a for a in (record.args or ()))
        except Exception:  # noqa: BLE001
            pass
        return True


logging.getLogger("uvicorn.access").addFilter(_MaskToken())


app.add_middleware(BodyGuard)


@app.get("/health")
async def health():
    return {"ok": True}


@app.get("/api/session")
async def session(request: Request, x_access_key: str = Header(default="")):
    s = get_settings()
    _limit("session:" + (request.client.host if request.client else "?"), 30)
    if not s.demo_mobile or not s.demo_password:
        raise HTTPException(503, "Demo sign-in is not configured")
    if s.demo_access_key and not same_key(x_access_key, s.demo_access_key):  # no key configured = open demo, nothing is asked
        return JSONResponse({"message": "Access key required"}, status_code=401)
    try:
        sess = await demo_session()
    except AuthError as e:
        log.error("session failed: %s", e)
        return JSONResponse({"message": "Could not sign in to AutoRocket"}, status_code=502)
    return {"token": sess.token, "company": sess.company}


@app.get("/api/meta")
async def meta(authorization: str | None = Header(default=None)):
    p = _principal(authorization)
    n = len(agents_mod.allowed_for(p))
    return {"model": get_settings().model, "role": p.role, "name": p.name, "tables": len(catalog_for(p).tables),
            "voice": voice_mod.enabled(), "max_upload_mb": get_settings().max_upload_mb, "access": access_summary(p, n),
            "multi_company": p.multi_company, "companies": [nm for _, nm in p.companies],
            "company": await company_name(authorization[7:].strip(), p.tenant_id)}


@app.get("/api/agents")
async def list_agents(authorization: str | None = Header(default=None)):
    p = _principal(authorization)
    return {"agents": [
        {"key": a.key, "name": a.name, "tagline": a.tagline, "icon": a.icon, "color": a.color, "suggestions": a.suggestions}
        for a in agents_mod.allowed_for(p)
    ]}


@app.post("/api/transcribe")
async def transcribe(request: Request, authorization: str | None = Header(default=None)):
    p = _principal(authorization)
    _limit("voice:" + p.user_id, 12)
    if not voice_mod.enabled():
        raise HTTPException(503, "Voice input is not configured")
    audio = await request.body()
    try:
        return {"text": await voice_mod.transcribe(audio)}
    except voice_mod.VoiceError as e:
        raise HTTPException(422, str(e)) from None


class ChatMsg(BaseModel):
    role: str
    content: str = Field(default="", max_length=8000)
    memory: str | None = Field(default=None, max_length=3000)


_ATTACH_SEM = asyncio.Semaphore(3)  # at most 3 chats with files in flight (each holds several copies of up to 50 MB)


class Attachment(BaseModel):
    name: str = Field(max_length=120)
    mime: str = Field(default="", max_length=100)
    data: str = Field(max_length=70_000_000)  # base64 of up to 50 MB


class ChatReq(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    history: list[ChatMsg] = Field(default_factory=list, max_length=40)
    company: str = Field(default="", max_length=120)
    agent: str = Field(default="super", max_length=40)
    attachments: list[Attachment] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def _attachments_total(self):  # all files together stay within 50 MB (base64 is ~4/3 of the bytes)
        if sum(len(a.data) for a in self.attachments) > 70_000_000:
            raise ValueError("The files together are too large (limit 50 MB).")
        return self


@app.post("/api/chat")
async def chat(req: ChatReq, request: Request, authorization: str | None = Header(default=None)):
    p = _principal(authorization)
    _limit("chat:" + p.user_id, get_settings().rate_limit_per_min)
    company = "".join(ch for ch in req.company if ch.isprintable() and ch not in "\r\n").strip()[:80]
    p = dataclasses.replace(p, company=company)  # display-only label; keeps the token's claims

    if not agents_mod.get_agent(req.agent):  # never fall back to another agent: that would skip the token's `agents` list
        raise HTTPException(404, "Unknown assistant.")
    if not agents_mod.can_use(p, req.agent):
        raise HTTPException(403, "This assistant is not available for your role.")
    if req.attachments and _ATTACH_SEM.locked():
        raise HTTPException(429, "Several large uploads are being processed. Please try again in a moment.")
    # demo login: the server's own AutoRocket session; login from AutoRocket (handoff): the user's own token, so the screen APIs apply HIS permissions
    if req.agent == "accountant" and p.multi_company:
        raise HTTPException(409, "The AI Accountant works on one company at a time. Select a single company in AutoRocket and open it again.")
    access = await access_token_for(p.user_id) or (authorization or "")[7:].strip()
    # the company's own AI key (OS Company Profile), Claude or OpenAI; else the server key (demo / Render); else a clear message
    try:
        tk = await tenantkey.resolve(p.tenant_id)
        if tk is None and p.multi_company:  # "All Companies": the home company has no key -> the key of another company of the same organisation (ids from the verified token only)
            for cid, _ in p.companies:
                if cid != p.tenant_id and (tk := await tenantkey.resolve(cid)):
                    break
    except tenantkey.TenantKeyUnavailable:  # a database problem must never silently switch to another key
        raise HTTPException(503, "Could not read your company's AI settings right now. Please try again in a moment.") from None
    if tk:
        llm, model = agent_mod.client_for(tk), (get_settings().openai_model if tk.provider == "openai" else get_settings().model)
    elif get_settings().anthropic_api_key:
        llm, model = None, None
    else:
        raise HTTPException(409, "AI is not set up for your company yet. Ask your admin to add the AI key in AutoRocket (Company Profile).")

    async def gen():
        held = bool(req.attachments)
        if held:
            await _ATTACH_SEM.acquire()
        agen = run_turn(p, [m.model_dump() for m in req.history], req.message, access, req.agent, [a.model_dump() for a in req.attachments] or None, llm, model, bool(tk))
        try:
            async for ev in agen:
                if await request.is_disconnected():
                    return
                yield f"data: {json.dumps(ev, ensure_ascii=False, default=str)}\n\n"
        except Exception:  # noqa: BLE001
            log.exception("chat stream failed")
            yield 'data: {"type":"error","message":"Something went wrong. Please try again."}\n\n'
        finally:
            await agen.aclose()
            if held:
                _ATTACH_SEM.release()

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


_FILE_GONE = "This file has expired or is not yours. Ask again to create it."


@app.get("/api/files/{file_id}")
async def download_file(file_id: str, authorization: str | None = Header(default=None)):
    """A report file the assistant created for THIS user (in memory, 20 minutes). Anyone else, or an expired id, gets the same 404."""
    p = _principal(authorization)
    _limit("files:" + p.user_id, 60)
    f = reports_mod.STORE.get(file_id[:64], p.user_id, p.tenant_id)
    if f is None:
        return JSONResponse({"detail": _FILE_GONE}, status_code=404, headers={"Cache-Control": "no-store"})
    return Response(f.data, media_type=f.content_type, headers={
        "Content-Disposition": f'attachment; filename="{reports_mod.safe_header_name(f.name)}"', "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


_PDF_SEM = asyncio.Semaphore(3)  # at most 3 answer-PDF renders at once (CPU)


class ExportItem(BaseModel):
    question: str = Field(default="", max_length=4000)
    answer: str = Field(default="", max_length=60000)


class ExportPdfReq(BaseModel):
    title: str = Field(default="", max_length=120)
    agent: str = Field(default="", max_length=60)
    company: str = Field(default="", max_length=120)
    items: list[ExportItem] = Field(min_length=1, max_length=60)


@app.post("/api/export/pdf")
async def export_pdf(req: ExportPdfReq, authorization: str | None = Header(default=None)):
    """A formatted PDF of chat answers (markdown rendered by the server). Content is never logged or stored."""
    p = _principal(authorization)
    _limit("exportpdf:" + p.user_id, 20)
    clean_ = lambda s, n: "".join(ch for ch in s if ch.isprintable() and ch not in "\r\n").strip()[:n]  # noqa: E731
    items = [i.model_dump() for i in req.items if i.question.strip() or i.answer.strip()]
    if not items:
        raise HTTPException(422, "Nothing to export.")
    if _PDF_SEM.locked():
        raise HTTPException(429, "Several PDFs are being created. Please try again in a moment.")
    async with _PDF_SEM:
        try:
            data = await asyncio.to_thread(reports_mod.build_answers_pdf, clean_(req.title, 120), clean_(req.agent, 60), clean_(req.company, 120), items)
        except Exception:  # noqa: BLE001
            log.exception("answer pdf failed")  # no content in the log
            raise HTTPException(500, "Could not create the PDF. Please try again.") from None
    name = f"autorocket-{reports_mod.file_name(clean_(req.agent, 30) or 'answer', 'pdf')}"
    return Response(data, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{reports_mod.safe_header_name(name)}"', "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


mimetypes.add_type("font/woff2", ".woff2")  # self-hosted Inter: the static mount must send a font type (the stdlib does not know .woff2 everywhere)
_STATIC = Path(ROOT) / "static"
_idx: tuple | None = None


def _index_html() -> str:
    """index.html with a content version on its three assets (/style.css?v=<hash>): a browser can never mix a new page with an old
    cached style.css/app.js after a deploy (the cause of a half-styled chat inside the OS popup)."""
    global _idx
    files = [_STATIC / n for n in ("theme.js", "style.css", "app.js", "index.html")]
    sig = tuple(f.stat().st_mtime_ns for f in files)
    if _idx and _idx[0] == sig:
        return _idx[1]
    v = hashlib.sha1(b"".join(f.read_bytes() for f in files[:3])).hexdigest()[:10]
    html = re.sub(r'(src|href)="(/(?:theme\.js|style\.css|app\.js))"', lambda m: f'{m.group(1)}="{m.group(2)}?v={v}"', files[3].read_text(encoding="utf-8"))
    _idx = (sig, html)
    return html


@app.get("/")
@app.get("/index.html")
@app.get("/workspace")
@app.get("/workspace/{agent_key}")
async def workspace(agent_key: str = ""):
    """The page. AutoRocket OS opens /workspace/<agent>?token=... (same URL shape as AI Boardroom); the page picks the agent itself."""
    return HTMLResponse(_index_html(), headers={"Cache-Control": "no-store"})


app.mount("/", StaticFiles(directory=str(Path(ROOT) / "static"), html=True), name="static")
