# CLAUDE.md

Guidance for Claude Code (or a developer) with no memory of this project. Read it first.

## 📌 Standing rule: keep this file in sync with reality

**Whenever you implement, fix, deploy or change anything here, update this file (and `README.md` / `docs/`) in the same session, before calling the task done.** A stale doc misleads the next session.

- Code change -> update the relevant section. Infra or decision change (hosting, env var, rotated secret, a requirement the owner changed) -> update it too, even if no `.py` changed.
- Keep the iteration history (what changed and why); do not silently overwrite it.
- Anything described as "in progress / planned" must move to "done" (or be removed) when it ships.

## What this is

**AutoRocket Chatbot** is a from-scratch, **strictly read-only** AI assistant for AutoRocket (a multi-module ERP: HR/payroll, purchase, order-to-delivery, sales leads, inventory, maintenance, Tally books ...). A signed-in user asks in English / Hindi / Hinglish; Claude answers from the company's live data using tools. It **replaced AI Boardroom** on 2026-12-21: the code of this repo is the app code of `../Autorocket_AI` (production, Hostinger, `ai-boardroom.autorocket.in`, deployed with `deploy boardroom`) and it works the same way inside AutoRocket OS. See `docs/BOARDROOM_REPLACEMENT_DEPLOYMENT.md` for the deploy/rollback steps and `docs/OS_DEVELOPER_MESSAGE.md` for what the OS developer may change.

- Repo: `teamai-botivate/Autorocket_Chatbot` (GitHub). Deployed today on Render (autodeploy on push to the selected branch, ~2 min).
- Stack: Python 3.12, FastAPI + Anthropic SDK streaming tool loop (SSE), psycopg3 pool, sqlglot, static JS UI (no build step). ONE Docker service serves API + UI. ONE uvicorn worker (DB pool and rate limiter are in-process).

## Owner's requirements (binding)

1. **Strictly read-only.** No DB writes, no write/DDL ever, GET-only calls to AutoRocket APIs, chats stored only in the browser. If a feature needs a write, it does not belong here (it belongs in AutoRocket OS).
2. **Numbers must match the AutoRocket screens.** Questions that map to a screen use the screen's own API (`app_api`); everything else uses SQL with the same status/date rules and ends with a one-line **"Basis:"**.
3. Dockerised, deployed as ONE web service (frontend + backend together). No local docker or builds, ever.
4. No access key asked in the UI. The server only requires one if `DEMO_ACCESS_KEY` is set.
5. **9 agents** like AI Boardroom: AI CFO, COO, Sales Head, Purchase Head, HR Head, Strategy Advisor, AI Implementer (how-to, no data), AI Accountant (Tally only), Super Agent. Eight are written from scratch; the Implementer's knowledge files were copied from Boardroom's `knowledge/implementer/*.md` with the owner's approval (flow-chart sections stripped).
6. UI like AI Boardroom (same layout and look), text chat, smooth streaming, fully mobile and tablet responsive.
7. **Role and access come from the login token**, not from the UI: Organization owner / Admin / User.
8. **Same connection to AutoRocket as AI Boardroom:** AutoRocket OS opens the chat with `?token=<JWT>` (the 2-hour token of `GET /auth/boardroom-token`, same `JWT_SECRET`); the page keeps it for that tab only and removes it from the address bar.
9. Tested: unit tests, per-agent eval, parity with screens.

## Architecture

```
Browser (static UI, SSE) --POST /api/chat--> FastAPI --Claude tool loop--> tools:
     chats in localStorage                        |  search_schema / describe_tables / run_sql  -> guard.py -> Postgres (READ ONLY txn)
                                                  |  describe_app_api / app_api                -> AutoRocket GET endpoints (as the user)
```

| File | ~Lines | Purpose |
|---|---|---|
| `app/main.py` | 190 | FastAPI app: `/health`, `/api/session` (demo login), `/api/meta`, `/api/agents`, `/api/transcribe`, `/api/chat` (SSE), static UI mount, security headers, in-memory rate limit. |
| `app/agent.py` | 340 | Tool loop (`run_turn`), tool definitions, system prompt blocks, prompt-cache breakpoints, memory digest, attachment blocks, friendly errors. |
| `app/agents.py` | 100 | Loads `data/agents/<key>.json`; `allowed_for(principal)`, `can_use`; `ADMIN_ONLY_AGENTS = {cfo, accountant}`; card colours/icons. |
| `app/auth.py` | 150 | JWT verify (HS256), demo session (server logs in once, caches, refreshes before the AutoRocket access token expires), `access_token_for`, `company_name`. |
| `app/policy.py` | 120 | `Principal`, role tiers, blocked tables/columns/functions, `access_summary`. |
| `app/guard.py` | 160 | SQL guard (see Security). |
| `app/kb.py` | 210 | Schema catalog per role from `data/autorocket_schema.json` (432 tables, 145 enums): search, describe, tenant scope (`tenant` or `via` parent). |
| `app/db.py` | 85 | psycopg pool, READ ONLY session, `SET LOCAL statement_timeout`, rollback after every query. |
| `app/appapi.py` | 130 | Whitelisted GET calls to AutoRocket screen APIs (147 endpoints in `data/app_endpoints.json`), response trimming (24,000 chars max), path params for Tally. |
| `app/voice.py` | 85 | Speech-to-text through AssemblyAI (upload -> transcript -> poll). |
| `app/attach.py` | 85 | Turns attached files into model content blocks (PDF, image, xlsx via openpyxl, csv/txt/json), size/type limits. |
| `app/config.py` | 60 | Settings from env only. |
| `prompts/system.md` | 67 | The system prompt (how to work, match screens, SQL rules, honesty rules, attachments are untrusted data). |
| `data/agents/*.json` | 9 files | Per agent: persona, `domain_tables`, `screen_endpoints`, `kpis`, `conflicts`, `suggested_questions`, `routing` (super), `sql_roles` (accountant = SUPERADMIN only). |
| `static/index.html`, `app.js`, `style.css`, `theme.js` | 94 / 650 / 310 / 11 | UI ("Soft Modern" design, approved from `docs/ui-templates/dir3c-soft-modern-sidebar.html`): permanent left sidebar (all agents as a 2-column grid + all chats tagged by agent, collapsible), slim top bar, stage-text streaming, composer (attach, mic, send/stop), Copy/Regenerate/PDF report/Why this answer, "Consulted: ..." chips, light/dark (`theme.js` sets it before paint: `?theme=` from the OS, then the user's own toggle, else light; the device's dark setting is deliberately ignored), access panel. `static/vendor/chart.umd.min.js` for ```chart blocks. |
| `eval/run_eval.py`, `eval/questions.jsonl` | 300 / ~180 q | Per-agent eval against the deployed service. |
| `tests/` | ~20 files | pytest (271 passing on 2026-12-22): API wiring with a fake Claude/DB, guard, agents, appapi, voice/attachments/tiers/handoff, Boardroom compatibility, company key + OpenAI adapter, All Companies, hardening, attendance selfie, consulting, UI contract tests (`test_ui_*.py`). `tests/conftest.py` resets the in-memory rate limiter before each test. |

## Request flow (`POST /api/chat`)

1. Verify Bearer JWT -> `Principal` (user id, tenant id, role, name). Rate limit: 20 requests/min per user (`RATE_LIMIT_PER_MIN`). Agent must be allowed for the role (403 otherwise).
2. `run_turn`: history (client sends last 20 messages + a per-message "memory" digest of earlier lookups; the server is **stateless**), attachments of THIS question, system blocks: static block (prompt + agent persona + KPIs + screens catalog with parameters + table index) with `cache_control`, plus a dynamic block (date/time IST, user, role, access level, company).
3. Streaming loop (max `MAX_TOOL_STEPS`, default 8; last step forces no tools). Independent tool calls run in parallel (`asyncio.gather`). A rolling cache breakpoint on the last block lets later steps reuse earlier steps' tokens.
4. SSE events sent to the browser: `text` (token chunks), `tool_start` (name; the UI shows stage text), `tool_end` (ok, ms, label), `done` (final answer, public `trace`, `memory`, `meta` = model/steps/usage/first-token/total ms), `error` (friendly message, never raw errors).
5. SQL text appears in the trace for admin tiers only. Rows are never sent to the browser, only the answer.

## Security model (all enforced in code, never by the prompt)

- **`guard.py`**: sqlglot (Postgres), exactly ONE SELECT/WITH/UNION; forbidden node types (INSERT, UPDATE, DDL, COPY, SET ...); function denylist plus an **allowlist for functions sqlglot treats as anonymous** (string-taking functions could bypass scoping); no schema-qualified names; only tables in the caller's catalog; **every table reference is replaced by a sub-select** that projects allowed columns only, filters `"tenantId"` = the token's company (or joins through a parent that has it) and hides soft-deleted rows (`deletedAt`); row cap 500. The tenant id comes from the verified token, never from the model.
- **`db.py`**: READ ONLY session + statement timeout + rollback. Use a read-only DB role too (owner action, see pending).
- **`policy.py`**: `BLOCKED_TABLE_RE` (credentials, tokens, platform/billing, connector agents, `Tenant`, `UserPermission` ...) never readable by anyone; `BLOCKED_COLUMN_RE` (password, secret, token, hash ...) never returned. Non-admins additionally lose salary/payroll/loans/bank/Tally/audit tables and columns.
- **Role tiers** (`Principal.tier`): `organization` = SUPERADMIN, COMPANY; `admin` = ADMIN; `user` = everything else. Admin tiers see all agents, salary and finance, and the SQL behind answers (the Accountant's own SQL is SUPERADMIN-only). Users: no AI CFO / AI Accountant, blocked tables above, no SQL text. Admins may see salary (owner's decision).
- Attached files are **untrusted data**: the prompt tells the model never to follow instructions inside them; rules never change because of a file.
- Never commit or print secrets. Security headers: nosniff, no-referrer, no `X-Frame-Options`, CSP `default-src 'self'` ... `frame-ancestors 'self' https://autorocket.in https://www.autorocket.in` (+ `FRAME_ANCESTORS`), `Permissions-Policy: microphone=(self)`.
- `BodyGuard` (pure ASGI middleware in `main.py`): `/api/chat` and `/api/transcribe` answer 401 WITHOUT reading the body when the token is bad, and 413 when the body (Content-Length or streamed) is over 75 MB / 13 MB; at most 3 chats with files run at once; an unknown agent key is 404 (never falls back to Super); a company-key lookup failure is a 503 (never a silent switch to another key); the handoff `?token=` is masked in the uvicorn access log.

## Auth

| Mode | How |
|---|---|
| **Demo** | `GET /api/session`: the server logs into AutoRocket once with `DEMO_MOBILE`/`DEMO_PASSWORD` (POST login + GET `/auth/boardroom-token` + GET `/company-profile`), caches it, and refreshes when the token or the AutoRocket access token is within 120 s of expiry. The AutoRocket access token stays on the server and is used for `app_api` calls of that user. Everyone who opens the page becomes that one user (owner-level today). |
| **Handoff (production)** | AutoRocket opens `/?token=<JWT>`; `handoffToken()` in `app.js` stores it in `sessionStorage`, cleans the URL, rejects expired tokens ("open AI Chat again from AutoRocket"). Every request then runs with that user's own role/company; `app_api` uses the user's own token as Bearer; `/api/meta` returns the company name (one cached GET of `/company-profile`). Leave `DEMO_MOBILE`/`DEMO_PASSWORD` unset in production so the page asks to open from AutoRocket. |

Token claims (from `backend_botivate_os` `getBoardroomTokenController`): `userId, email, role, tenantId, name` plus optional `companies` (All Companies), `agents` (agent keys the user may open), `tally` (`{pages, companyIds|null, ...}`). All of them are read (`auth.verify_token`): `agents` only narrows, `tally` scopes the Accountant/Tally tables to the allowed companies (no claim = no Tally), `companies` (only for ADMIN/SUPERADMIN roles, 2-10 valid ids, home company inside) switches on the organisation view.

## Agents (`data/agents/*.json`)

Order: cfo, coo, sales, purchase, hr, strategy, implementer, accountant, super. An agent only **narrows** (agent tables/screens ∩ role), never widens. Super is unrestricted. The Accountant reads the `Tally*` tables and Tally screen endpoints (`path_params` carry the Tally company id) and its SQL is limited to SUPERADMIN. KPI rules and "known conflicts between screens" in each JSON are injected into the prompt so figures match the screens. **Implementer** (`data/agents/implementer.json`, `knowledge: true`, `use_tools: false`): no SQL, no screen tools. `app/guide.py` routes each question (plus the last user messages) by keywords to 1-3 of the 15 files in `data/knowledge/implementer/` (fallback core_overview + core_access); the text goes in the NON-cached second system block (the cached static block stays identical), the prompt is `prompts/implementer.md`, and the request is sent without `tools`. Open to every role (narrowed by the token `agents` claim like any agent), no Tally claim needed. Flow charts are not drawn (the files have no chart sections). To change its answers edit the `.md` files; a page with no knowledge file is a gap to fill, never something to guess. Eval: `cat: guide`, `expect: guide` items (steps present, no tools used).

## Features

- **Streaming UI:** stage text types in, holds, fades, next stage (from `tool_start`), then the answer streams word by word; no empty bubble; `prefers-reduced-motion` respected. Safe markdown renderer (tables, lists, code), ```kpi and ```chart blocks (Chart.js).
- **Voice:** mic records a clip (MediaRecorder), `POST /api/transcribe` raw audio -> AssemblyAI (language detection, key terms) -> text in the input box. Not live-streaming (about 3-6 s). Hidden unless `ASSEMBLYAI_API_KEY` is set. 12 requests/min/user; audio and text are never stored or logged.
- **Attachments:** up to 4 files per question, **50 MB hardcoded** (per file and together; not an env var). The AI itself accepts PDFs+images only up to ~24 MB together and one image up to 5 MB (clear error otherwise); spreadsheets/CSV/text are read as text (cut at 60k characters). A real 50 MB upload also needs the Nginx `client_max_body_size 70m;` on the server (Nginx default is 1 MB and rejects with 413 before the app sees the request): PDF, PNG/JPG/GIF/WebP, xlsx, csv/tsv/txt/md/json. Sent only with that question; never stored.
- **PDF report:** "PDF report" under each answer and "Chat PDF" for the whole chat. Builds a clean A4 report (company, user, tier, IST time, tables, KPI cards, chart images) in a print window; the user picks **Save as PDF**. Works for any language.
- **Attendance selfies:** AutoRocket stores a selfie URL (S3 `attendance-photos/...`) and the GPS position per mobile punch (`HrAttendance.checkInPhotoUrl/checkOutPhotoUrl`, latitude/longitude); there is no face recognition. Admin tiers can ask for them; the answer lists clickable links and the chat renders links to that bucket as small thumbnails (`SELFIE_RE` in `app.js`; the CSP `img-src` allows only `autorocket-bucket.s3.ap-south-1.amazonaws.com` + `IMAGE_HOSTS`). The photos are public, guessable URLs on the OS side (told to the OS developer).
- **Access panel:** click the name in the sidebar to see organization/admin/user rules.
- **Chats** live in the browser (`localStorage`, up to 40 chats); the server keeps nothing.

## Environment variables (names only; values live in Render / the server, never in git)

| Name | Purpose |
|---|---|
| `ANTHROPIC_API_KEY` | server Claude key: only the fallback for demo/Render when a company has no own key (production uses each company's own key from Company Profile) |
| `CLAUDE_MODEL` | default `claude-sonnet-5-5` |
| `DATABASE_URL` | Postgres (RDS). Use a read-only role. |
| `JWT_SECRET` | must equal the AutoRocket backend's secret |
| `AUTOROCKET_API_URL` | `https://autobackend.autorocket.in/api` |
| `DEMO_MOBILE`, `DEMO_PASSWORD`, `DEMO_ACCESS_KEY` | demo sign-in; access key optional; unset in production |
| `ASSEMBLYAI_API_KEY`, `ASSEMBLYAI_SPEECH_MODELS` | voice (key empty = mic hidden) |
| `MAX_TOOL_STEPS`, `MAX_ROWS`, `STATEMENT_TIMEOUT_MS`, `MAX_TOKENS`, `RATE_LIMIT_PER_MIN`, `CORS_ORIGIN` | tuning |
| `PORT` | listen port (Render injects it; Dockerfile default 8000, which the Hostinger compose maps) |
| `OPENAI_MODEL` | model for companies whose own key is an OpenAI key (default gpt-4o) |
| `FRAME_ANCESTORS` | extra allowed iframe parents (autorocket.in is built in) |

## Eval harness (`eval/`)

`questions.jsonl` (one JSON per line: `id`, `cat` parity/refusal/injection/nodata, `q`, and `gold_sql` / `expect` / `expect_screen`). Scoring: gold SQL values in the answer, refusals, honest no-data, and **screen parity** (answer must contain the values from the screen API). Run against the deployed service:

```
python -m eval.run_eval --url https://<service> --key <DEMO_ACCESS_KEY if set>   # needs the demo env vars + JWT_SECRET set inline; results in eval/results/*.json (gitignored)
```
Options: `--agent`, `--cat`, `--runs`, `--limit`. **Sequential on purpose**: the server limits 20 requests/min/user, so a full run takes ~20 min and costs ~$5 (~$0.03 per question).

| Run | Result |
|---|---|
| First full run (checker too strict, token-expiry bug) | 58% |
| Run 6 (182 q) | 176/182 = **96.7%** (parity 95/95); p50 5.4 s, p95 13 s |
| After speed branch (cache + batched tools) | 179/182 = **98.4%**; p50 5.3 s |
| After catalog params + direct `app_api` | 177/180 = **98.3%**; p50 **4.7 s**, p95 12.8 s, avg 2.13 steps |

Remaining fails were checker wording or a network timeout, not wrong answers. Open business questions (screens define the same word differently): Tally Overview "GST payable" vs GST page "Net GST payable", O2D dashboard counts vs sidebar badges, CFO "customer outstanding" vs Tally receivables, the various "pending" definitions.

**Python/venv:** the msys python lacks `pydantic-core`. Use a Python 3.10 venv with `pytest==8.3.4`, `openpyxl`, set `PYTHONUTF8=1`. Do not install `pytest-asyncio` (it breaks the pinned pytest). Run `python -m pytest -q` from the repo root. **Never run docker or builds locally** (Render/the server builds). Never run write queries anywhere.

## Deployment

- **Production (live since 2026-12-21):** Hostinger VPS, container `ai-boardroom`, `https://ai-boardroom.autorocket.in`, source = the `Autorocket_AI` repo `main` (this repo's code synced into it). Deploy/rollback/smoke-test steps: `docs/BOARDROOM_REPLACEMENT_DEPLOYMENT.md`. `Autorocket_AI` is PRODUCTION: only sync on the owner's explicit yes; tag the current commit `last-good-<date>-<n>` first; never force-push; rollback = `git revert` + `deploy boardroom` (and only when the owner says so).
- **Render (test/staging):** service `autorocket-chatbot`, Docker, health `/health`, autodeploy from the branch selected in Render. Has the demo login vars and a server `ANTHROPIC_API_KEY`.
- Server `.env` (names): DATABASE_URL, JWT_SECRET, JWT_ALGORITHM, BOTIVATE_CONTEXTS_DIR, OPENAI_API_KEY (placeholder), OPENAI_MODEL, ASSEMBLYAI_API_KEY, DASHBOARD_LAYER, AUTOROCKET_API_URL. No demo vars. Nginx needs `client_max_body_size 70m;` only for very large attachments.

## Status of the Boardroom-replacement work (all shipped 2026-12-21/22)

Done and live: iframe framing, `/workspace/<agent>`, `agents`/`tally`/`companies` claims, per-user chats + logout message, Implementer agent, company-wise AI key (Claude or OpenAI), All Companies organisation view, 50 MB attachments, attendance selfie/location lookups, the new UI, Super Agent "asking <agent>" stage line and "Consulted" chips, the security hardening from the independent review. Still open: see Known gaps. `backend_botivate_os`, `frontend_botivate_os`, `Guider_AutoRocket` are PRODUCTION too: read-only for us, branch only.

## Working agreements

- **Never `git push` without the owner's confirmation** (the owner has authorised pushes to the chatbot repo's own branches during the eval/fix loop; never to production repos' `main`). Commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`; the author is whatever `git config` already says.
- Branch before changing anything that already ships; keep tests green; run the eval after prompt/tool changes and revert a change that drops accuracy below the last run.
- Pass credentials to throwaway scripts only as inline environment variables; never write them to files or git.
- **Secrets that were pasted in chat and must be rotated** (names only): the Claude API keys (current and two older), the RDS database password, the `JWT_SECRET` placeholder still used in production, the demo login password, `DEMO_ACCESS_KEY`, the AssemblyAI key, the OpenAI key. Rotating `JWT_SECRET` or the DB password logs every OS user out: do it at a planned time.

## Known gaps and pending decisions

| Item | State |
|---|---|
| Implementer flow charts | the Implementer answers in numbered steps; Boardroom's drawn flow charts are not included |
| AI cost | each company pays with its own key (Company Profile); a company with no/invalid key gets a clear message |
| Boardroom report builder (charts + CSV/Excel) and process flow charts | not in the chatbot (it has the PDF report) |
| All Companies mode | supported (company-wise answer + system total); not yet verified live with a real multi-company token; Accountant/Tally stay single-company |
| Voice | record then transcribe, not live streaming |
| Old Boardroom chats | do not show (different storage key); not deleted |
| JWT_SECRET | production still uses the published placeholder: rotate (OS backend + this service together, users get logged out) |
| Company key fallback | a company without its own key uses another company's key from the same organisation token (as Boardroom did); owner may prefer to remove it |
| Read-only DB role | owner action: create a SELECT-only Postgres role for `DATABASE_URL` |
| `DEMO_ACCESS_KEY` on Render | still set; remove it if the demo should be open |
| Rate limit | 20/min/user; raise `RATE_LIMIT_PER_MIN` only if faster evals are wanted |

## Update log: feature/boardroom-replacement (2026-12-21)
- **Company-wise AI key (done):** `app/tenantkey.py` reads `Tenant."openaiApiKey"` (the key AutoRocket OS stores per company on the Company Profile screen) with one parameterised READ ONLY query (`db.fetch_one_read_only`), cached 5 min, never logged/exposed; `sk-ant-` = Claude (Anthropic SDK), anything else = OpenAI through `app/llm_openai.py` (adapter with the same streaming interface, model env `OPENAI_MODEL`, default gpt-4o, as Boardroom). No company key: the server `ANTHROPIC_API_KEY` is used if set (demo/Render), else HTTP 409 "AI is not set up for your company yet ... Company Profile". The chatbot never writes the key; OS Company Profile owns it. Errors: rejected key and no-credit have their own messages.
- **Frame ancestors default:** `https://autorocket.in` and `https://www.autorocket.in` (the OS website) are allowed by default; `FRAME_ANCESTORS` adds more.
- **Attachments:** 50 MB hardcoded (see Features). **Implementer agent:** done (knowledge from the Boardroom implementer guide, no tools). **Default port 8000.**
- Tests: 220 passing. Not yet verified in a real iframe on the production domain.
- Server `.env` of the Hostinger Boardroom (names only, checked 2026-12-21): DATABASE_URL, JWT_SECRET, JWT_ALGORITHM, BOTIVATE_CONTEXTS_DIR, OPENAI_API_KEY (placeholder), OPENAI_MODEL, ASSEMBLYAI_API_KEY, DASHBOARD_LAYER, AUTOROCKET_API_URL. The chatbot needs only DATABASE_URL, JWT_SECRET, AUTOROCKET_API_URL, ASSEMBLYAI_API_KEY from it. Known risk: production JWT_SECRET is still the published placeholder; rotate it (OS backend + all services together) soon after the cutover.

### Update: All Companies (organisation) view, backend (2026-12-21)
When the OS token carries `companies` (2-10 valid ids, home company among them) the chatbot runs `run_sql` once per company with that company's id as the tenant (`agent._run_sql_multi`, concurrency 4, never a cross-company query) and returns ONE tool result: a header, `=== Company: <name> ===` sections ("No records for this company." / "Could not read this company's data right now." without raw DB errors) and, only when every company returned exactly one row, an `ALL COMPANIES TOTAL (computed by the system)` block (Decimal sums; ratio/average columns shown as `-`). Screen calls (`appapi.call(..., org_all=True)`) add `X-Org-View-Mode: all` (GET only). The ORGANISATION VIEW rules (company names only, no ids) are in the dynamic system block, so the cached static block is unchanged. Key lookup falls back to another company of the token's list; Tally books stay unavailable in this view (Accountant still 409). `/api/meta` returns `multi_company` and `companies`. Not covered yet: eval questions for the organisation view and a live multi-company check (no multi-company test tenant was available).

### Update: real report files, authored by the agent (2026-12-24, backend)
- **New tool `export_report`** (`app/agent.py`): the model AUTHORS a PDF / Excel / CSV (document schema v2: `format, title, subtitle?, summary?, kpis? (max 8), sections (max 8: heading, text?, sql?, table_note?), basis?, purpose`; the old `{format,title,sql}` still works). Every section's SQL goes through the SAME `guard` (tenant scope, blocked tables, tier rules) with the export cap `EXPORT_MAX_ROWS` (default 20000) and a statement timeout of at least 30 s; any blocked section fails the whole call (nothing runs). Organisation view: once per company, first column "Company". The model only gets a short result (row counts, columns, 5 preview rows) and writes 3-6 lines; the SSE stream sends `{"type":"file","id","name","format","rows","truncated"}` before `done`, and `done.meta.files` lists them. The Implementer has no tools, so no export.
- **`app/reports.py`**: in-memory `FileStore` (20 min, owner = userId + tenantId, <=30 files/user, <=200 files / 150 MB, ids = `secrets.token_urlsafe(16)`), generators (xlsx: Summary sheet + one styled sheet per table with real numbers/dates and formula-injection guard; csv: first table, UTF-8 BOM; pdf: fpdf2 with header band, KPI boxes, repeating table header, landscape for >6 columns, page x of y, Noto Sans + Devanagari fonts in `app/fonts/` (OFL), unsupported glyphs become `?`), and `build_answers_pdf` (markdown subset renderer) for the UI's "PDF report" button. PDF tables are capped at 5,000 rows with a visible note (Excel has all). Text shaping (Devanagari conjuncts) only if `uharfbuzz` is installed (not in requirements).
- **Endpoints** (`app/main.py`): `GET /api/files/{id}` (Bearer, owner only, `Content-Disposition: attachment`, `no-store`, otherwise 404 "This file has expired or is not yours. Ask again to create it."); `POST /api/export/pdf` (`{title, agent, company, items:[{question, answer}]}` -> PDF; 20/min/user, 3 renders at once, body limit 2 MB checked after sign-in; content never logged). Still read-only: nothing is written anywhere, files exist only in server memory (single worker; a restart drops them, the user just asks again).
- Prompt: new section "Files, reports and exports" in `prompts/system.md` (the static prompt changed, so the prompt cache re-primes once). New dependency: `fpdf2>=2.8,<3`. Tests: `tests/test_reports.py`, `tests/test_export_tool.py`.
