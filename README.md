# AutoRocket AI Chatbot (built from scratch)

Ask anything about your company's data; answers come from the live AutoRocket database. **Strictly read-only.**

```
Browser UI ──SSE──▶ FastAPI ──▶ Claude (tools: search_schema, describe_tables, run_sql)
                                   │
                                   └─▶ SQL guard ──▶ Postgres (READ ONLY transaction, statement timeout)
```

## How safety works (all enforced in code, not by the prompt)
- The model writes a SELECT; `app/guard.py` parses it (sqlglot, Postgres), allows **one SELECT/WITH only**, blocks dangerous
  functions, schema-qualified names and unknown tables, then **replaces every table by a sub-select** that projects only allowed
  columns, filters `"tenantId"` = the signed-in company (taken from the verified token) and hides soft-deleted rows. A row cap is added.
- Tables without `tenantId` are reachable only through a parent that has one (auto-joined).
- `app/policy.py`: credential/platform/billing tables and secret columns are never readable; payroll/finance/accounting only for admin roles.
- DB connection is `READ ONLY`, with a statement timeout, and rolled back after each query. Use a read-only DB user too.
- The server never writes to any database. Chats are stored in the browser (localStorage).
- Auth: same short-lived JWT as AutoRocket's `/auth/boardroom-token` (HS256, shared `JWT_SECRET`). Demo mode signs in once, server-side, as one fixed user.

## Run on Render
1. New Web Service from this repo (Docker, root directory = repo root). Health check `/health`.
2. Environment variables: see `.env.example` (`ANTHROPIC_API_KEY`, `DATABASE_URL`, `JWT_SECRET`, `DEMO_MOBILE`, `DEMO_PASSWORD`, `DEMO_ACCESS_KEY`).
3. Open the URL, enter the access key.

## Local (optional)
```
pip install -r requirements-dev.txt
cp .env.example .env   # fill it, then export the variables
uvicorn app.main:app --port 8000
pytest -q              # offline guard/catalog tests
```

## Numbers that match the AutoRocket screens
Dashboards compute numbers with their own rules (e.g. which statuses count, date windows). Re-deriving them in SQL drifts, so
`app/appapi.py` lets the model call the app's **own read-only GET APIs** (140 screen endpoints catalogued in `data/app_endpoints.json`,
each with the screen's exact rules) using the signed-in user's AutoRocket token (server side only). Screen questions -> screen API first;
everything else -> guarded SQL using the same status/date rules, with a "Basis:" line so the user can reproduce it in the UI.
Eval category `parity` compares chatbot answers with the screen API numbers.

## Evaluation
`eval/questions.jsonl` has questions with a **gold SQL** each. `python -m eval.run_eval` runs them against the real chatbot
(same guard, same tenant) and writes `eval/results/<time>.json` + prints accuracy, hallucination checks, p50/p95 latency and cost.
See `eval/README.md`. Grow the set to 300–500 questions before relying on the numbers.

## Connecting to AutoRocket later
Deploy as is (or on Hostinger), add an "AI Chat" card in the AutoRocket frontend that opens this site with the user's boardroom token, set the same `JWT_SECRET`, switch `DATABASE_URL` to a read-only role. No code change needed for the connection.

## Known limits / to confirm with the business
- Table/column deny-lists in `app/policy.py` and the role rules are a proposal; get them signed off.
- Business definitions (e.g. "pending") come from `data/autorocket_schema.json` descriptions; fix wording there to improve accuracy.
- Regenerate that JSON when the Prisma schema changes.

## Voice, attachments, PDF reports and access levels
- **Voice:** the mic records a short clip, the server sends it to AssemblyAI and puts the text in the chat box (Hindi, English, Hinglish). Set `ASSEMBLYAI_API_KEY` on the server; without it the mic is hidden. Audio is never stored.
- **Attachments:** up to 4 files per question (PDF, image, Excel, CSV, text, 5 MB each). Read for that question only, never stored, treated as untrusted data.
- **PDF report:** every answer has "PDF report", and the chat has "Chat PDF". It opens a clean report (company, user, date, tables, charts) in the browser's print dialog: choose **Save as PDF**.
- **Access levels:** Organization owner (SUPERADMIN/COMPANY), Admin (ADMIN), User (everything else). Everything is limited to the signed-in company. Users cannot open AI CFO / AI Accountant and cannot see salary, bank, Tally or audit data. Click your name in the sidebar to see your level.

### Login from AutoRocket (same as AI Boardroom)
AutoRocket opens `https://<this-service>/?token=<AUTOROCKET_JWT>` (the short-lived token of `/auth/boardroom-token`, same `JWT_SECRET`). The page keeps the token for that tab only, removes it from the address bar, and every request then runs with that user's own role and company. To make this the only way in, leave `DEMO_MOBILE` / `DEMO_PASSWORD` unset in production: the page then asks the user to open it from AutoRocket. The demo login stays available while those are set.
