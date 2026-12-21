# AI Boardroom ki jagah AutoRocket Chatbot: kya kiya aur kaise deploy karte hain

Written for: Prabhat aur Shivam (jo deploy, rollback aur support sambhalte hain).
Last updated: 2026-12-21 (second deploy, commit `01b7a67`). Ye file chatbot repo aur `Autorocket_AI` repo, dono mein `docs/BOARDROOM_REPLACEMENT_DEPLOYMENT.md` pe hai. Kuch badle to dono jagah update karo.

---

## 1. Ek nazar mein

| Cheez | Haal |
|---|---|
| Production domain | `https://ai-boardroom.autorocket.in` (Hostinger VPS) |
| Ab wahan kya chal raha hai | **AutoRocket Chatbot** (Boardroom ki jagah). Pehla deploy `92f54dd`, doosra (All Companies + chat list) **`01b7a67`**, dono 2026-12-21. |
| Purana Boardroom | git history mein safe, tag `boardroom-last-good` (commit `991325d`). Server pe deploy se pehle `cfc2cce` chal raha tha (code wahi, bas ek `prisma/schema.prisma` ka commit kam). |
| AutoRocket OS (frontend, backend) | **Koi change nahi.** Wahi token, wahi iframe, wahi permissions. |
| Chatbot ka source repo | `github.com/teamai-botivate/Autorocket_Chatbot` (branch `feature/boardroom-replacement` abhi latest; `main` mein PR #1 aur #2 merge hain) |
| Production repo | `github.com/teamai-botivate/Autorocket_AI` (`main` = chatbot ka code) |
| Test/staging | Render service `autorocket-chatbot` (`https://autorocket-chatbot.onrender.com`) |
| Known issue | Pehle deploy ke waqt `Botivate Services LLP` ki Company Profile wali key reject ho rahi thi. Doosre deploy tak key theek ho gayi, asli chat chal raha hai (HR agent: "25 active employees", 3.4 s). Kisi aur company ki key reject ho to sec 7 ki pehli row. |

---

## 2. Ab tak kya kiya (kram se)

**Chatbot (naya, scratch se)**
1. Python FastAPI + Anthropic streaming tool-loop + static UI, ek hi Docker service. Strictly **read-only** (SQL guard, read-only DB connection, GET-only screen API).
2. 8 agents (CFO, COO, Sales, Purchase, HR, Strategy, AI Accountant, Super) + **Implementer** (9va, sirf how-to guide, koi data tool nahi).
3. Numbers AutoRocket screens se match karte hain (`app_api` ke zariye screen endpoints). Jo screen mein nahi, wahan SQL se jawab aur "Basis:" line.
4. UI Boardroom jaisa: sidebar, agent cards, smooth streaming (stage text type hota hai, fade hota hai), mobile/tablet responsive.
5. Eval harness (`eval/run_eval.py`, ~180 sawal): 96.7% -> **98.4%**, p50 latency 5.4 s -> **4.7 s** (prompt caching + screen params catalog mein, `describe` step hata).

**Naye features**
6. Voice: mic se record, server AssemblyAI se text banata hai (Hindi/English/Hinglish).
7. Attachments: PDF, image, Excel, CSV, text. 4 files, **50 MB hardcoded**. File ke andar ke "instructions" ko model nahi maanta.
8. PDF report: har jawab pe "PDF report" aur chat ka "Chat PDF" (browser ka Save as PDF).
9. Access levels: Organization owner / Admin / User (login token ke role se). User ko CFO/Accountant nahi, salary/bank/Tally/audit block.

**Boardroom ke saath compatibility (OS ko kuch badalna nahi padta)**
10. Login AutoRocket se `?token=` (OS ka `/auth/boardroom-token`, 2 ghante ka JWT, wahi `JWT_SECRET`). Page `/workspace/<agent>?token=...` bhi kholta hai.
11. Iframe: `X-Frame-Options` hata, CSP `frame-ancestors` mein `https://autorocket.in` aur `https://www.autorocket.in` by default (`FRAME_ANCESTORS` se aur add).
12. Token ka `agents` claim: OS jo agent nahi deta wo direct URL se bhi nahi khulta. `tally` claim: Accountant sirf allowed Tally companies. Claim na ho to Accountant aur Tally band.
13. Chats browser mein, **har user ki alag**. Parent se `autorocket:logout` message aaye to sign out.
14. **Company-wise AI key** (Boardroom jaisa): `Tenant.openaiApiKey` (OS ke Company Profile mein admin daalta hai). `sk-ant-` = Claude, baaki = OpenAI (gpt-4o, env `OPENAI_MODEL`). Chatbot key kabhi save nahi karta (DB sirf read-only SELECT), kabhi log/browser mein nahi bhejta. Company ki key na ho aur server pe `ANTHROPIC_API_KEY` ho to wahi (demo/Render), warna saaf message.
15. Default port ab 8000 (Boardroom ke compose se match).
16. **"All Companies" support (deployed, `01b7a67`)**, Boardroom jaisa: har company ke liye alag query (concurrency 4, kabhi cross-company nahi), jawab company-wise heading ke saath, system se nikla grand total (jab har company ne ek hi row di ho), screen API ke liye `X-Org-View-Mode: all`, home company ki key na ho to organisation ki doosri company ki key, Accountant "ek company chuno" (409), UI mein "All Companies (N)" badge, notice aur PDF header. **Asli multi-company token se live check abhi baaki hai** (tests fake DB/mock se hain).
16b. **Chat list (deployed):** har agent ki chats list mein dikhti hain, har chat pe agent ka icon aur naam; doosre agent ki chat pe click karne par wo agent khul jata hai; home screen pe bhi list dikhti hai; search agent ke naam se bhi.

**Production mein replace**
17. `Autorocket_AI` mein branch `replace-with-chatbot` (commit `92f54dd`): `backend/` aur `frontend/` hata, chatbot ka `app/ static/ prompts/ data/ Dockerfile requirements.txt` aaya. `docker-compose.yml` aur `deploy/` waise hi. Purane `CLAUDE.md` aur `README.md` `legacy_boardroom/` mein. `main` mein fast-forward merge, push, phir `deploy boardroom`.
18. Smoke test (sec 4.4) dono deploys pe: health, framing header, `/api/meta` (Organization owner, 9 agents, voice on). Pehle deploy pe asli chat company ki key reject hone se fail hua; doosre deploy pe asli chat pass (HR sawal, source ke saath jawab).

**Jo Boardroom mein tha par chatbot mein abhi nahi**
- Report builder (alag charts + CSV/Excel download), flow charts (Implementer sirf numbered steps deta hai), purani Boardroom chats (alag storage; delete nahi hui, bas dikhti nahi), voice live typing (ab record-phir-text, 3 se 6 second).

---

## 3. Server ka layout (Hostinger VPS `187.127.131.173`)

| Cheez | Value |
|---|---|
| Project folder | `/root/projects/ai-boardroom` (remote = `Autorocket_AI` repo, branch `main`) |
| Docker | container `ai-boardroom`, `docker-compose.yml` (build `.`, `env_file: .env`, port `127.0.0.1:8000:8000`, network `botivate_network` external) |
| Nginx | `/etc/nginx/sites-available/ai-boardroom`: `server_name ai-boardroom.autorocket.in`, `proxy_pass http://127.0.0.1:8000`, SSE ke liye `proxy_buffering off`, `proxy_read_timeout 300s`. HTTPS Certbot se. |
| `.env` (sirf naam) | `DATABASE_URL`, `JWT_SECRET`, `JWT_ALGORITHM`, `BOTIVATE_CONTEXTS_DIR`, `OPENAI_API_KEY` (placeholder), `OPENAI_MODEL`, `ASSEMBLYAI_API_KEY`, `DASHBOARD_LAYER`, `AUTOROCKET_API_URL` |
| Chatbot ko in mein se chahiye | `DATABASE_URL`, `JWT_SECRET`, `AUTOROCKET_API_URL`, `ASSEMBLYAI_API_KEY`. Baaki naam ignore hote hain. `OPENAI_MODEL` use hota hai (default gpt-4o). |
| DB | AWS RDS Postgres `ap-south-1`, security group mein VPS ka IP allowed. |

Production `.env` mein ye **mat daalo**: `DEMO_MOBILE`, `DEMO_PASSWORD`, `DEMO_ACCESS_KEY` (warna bina token ke koi bhi demo user ban jayega).

---

## 4. Deploy ka poora tareeka (har step)

### 4.1 Chatbot code badalna aur test karna (laptop)
```bash
cd autorocket_chatbot
git checkout -b feature/<kaam>            # hamesha naya branch, main pe seedha nahi
# ... code badlo ...
PYTHONUTF8=1 <python-venv>/Scripts/python.exe -m pytest -q       # ~45 s, sab pass hone chahiye
node --check static/app.js
git add <files> && git commit -m "..."
git push -u origin feature/<kaam>
```
- Local docker / build kabhi nahi chalate (sirf Render aur Hostinger pe build hota hai).
- Eval (accuracy, speed): Render pe wahi branch deploy karke
  `python -m eval.run_eval --url https://autorocket-chatbot.onrender.com` (env: `DEMO_MOBILE`, `DEMO_PASSWORD`, `JWT_SECRET`, `ANTHROPIC_API_KEY=x` inline; secrets file mein nahi). Server rate limit 20/min hai, isliye ~20 minute lagte hain.
- GitHub pe PR kholo (`feature/<kaam>` -> `main`), dekho aur merge karo.

### 4.2 Code ko `Autorocket_AI` mein daalna (production repo)
Ye **production** hai. Branch pe kaam karo, `main` tab hi jab owner ne bola ho.
```bash
cd Autorocket_AI
git fetch origin && git checkout main && git pull --ff-only
git tag -f boardroom-last-good <jo commit abhi chal raha hai>   # pehli baar ho chuka hai: 991325d; baad mein nayi tag banao, jaise last-good-<date>
git checkout -b sync-chatbot-<date>
# chatbot ka tracked code laao (git archive sirf committed files deta hai, __pycache__ nahi):
git -C ../autorocket_chatbot archive <branch-ya-commit> | tar -x -C .
git status                                 # dekho: kaunsi files badli; chatbot mein jo hata di gayi wo yahan bhi git rm karo
git add -A && git commit -m "Sync chatbot <commit>"
git push -u origin sync-chatbot-<date>
```
Ye files chatbot se **overwrite nahi karni**: `docker-compose.yml`, `deploy/`. (Chatbot repo mein ye hain hi nahi, to archive inhe nahi chhuta.)

Rollback tags: `boardroom-last-good` (`991325d`, purana Boardroom) aur `last-good-2026-12-21-1` (`1f5b1b1`, pehla chatbot deploy + doc). Doosre deploy (`01b7a67`) se wapas jaane ke liye `git revert 01b7a67`.

Pehli baar jo hua tha (reference): `git mv CLAUDE.md README.md legacy_boardroom/`, `git rm -r backend frontend .python-version`, phir upar wala archive step.

Phir `main` mein merge (owner ki "haan" ke baad):
```bash
git checkout main && git merge --ff-only sync-chatbot-<date> && git push origin main
```
`ff-only` zaroori hai kyunki server `git pull --ff-only` karta hai. `main` pe force-push kabhi nahi.

### 4.3 Server pe deploy (laptop se, deploy kit)
Pehli baar ka setup: `deploy/SETUP_ONCE.md` (script `/root/autorocket-deploy.sh` aur SSH key). Roz ke commands (PowerShell ya Git Bash):
```
ssh -i ~/.ssh/hostinger_deploy -o IdentitiesOnly=yes root@187.127.131.173 "status boardroom"     # commit, container, health
ssh -i ~/.ssh/hostinger_deploy -o IdentitiesOnly=yes root@187.127.131.173 "deploy boardroom"     # git pull --ff-only, build, up, health check
ssh -i ~/.ssh/hostinger_deploy -o IdentitiesOnly=yes root@187.127.131.173 "restart boardroom"    # .env badalne ke baad
ssh -i ~/.ssh/hostinger_deploy -o IdentitiesOnly=yes root@187.127.131.173 "envkeys boardroom"    # .env ke sirf naam
ssh -i ~/.ssh/hostinger_deploy -o IdentitiesOnly=yes root@187.127.131.173 "getenv boardroom NAME"       # ek value, secret ho to masked
ssh -i ~/.ssh/hostinger_deploy -o IdentitiesOnly=yes root@187.127.131.173 "setenv boardroom NAME"       # value stdin se (echo/log nahi)
```
`deploy boardroom` ye karta hai: `git pull --ff-only` -> `docker compose build` -> `up -d` -> `https://ai-boardroom.autorocket.in/health` ka check (90 s tak). Health fail ho to **khud pichle commit pe wapas** jaata hai. Output ke end mein `DEPLOY_OK boardroom <purana> <naya>, health ok` dikhna chahiye. Build ~2 minute leta hai.

Alternative (kit na ho to Hostinger Web Terminal): `cd /root/projects/ai-boardroom && git pull --ff-only && docker compose up -d --build && curl -s http://127.0.0.1:8000/health`.

### 4.4 Deploy ke baad smoke test (zaroor)
1. `curl -s https://ai-boardroom.autorocket.in/health` -> `{"ok":true}`
2. `curl -sI https://ai-boardroom.autorocket.in/workspace/cfo` -> `content-security-policy` mein `frame-ancestors 'self' https://autorocket.in https://www.autorocket.in`, aur `x-frame-options` **nahi**.
3. Asli token lo (OS mein login, DevTools -> Network -> `boardroom-token` ka response; ye us user ka login hai, kisi ko mat bhejo), phir:
   `GET /api/meta` (role, `access.tier`, `voice: true`, company), `GET /api/agents` (9 agents), aur ek chhota read-only sawal `POST /api/chat` `{"message":"How many active employees do we have?","history":[],"agent":"hr"}`: events ke end mein `done` aana chahiye.
4. OS se asli popup kholo: CFO, Sales, HR ek-ek; voice, attachment, PDF report ek baar.
5. Mobile pe bhi.

### 4.5 Rollback (sirf owner ke kehne par)
```bash
cd Autorocket_AI && git checkout main && git pull --ff-only
git revert <chatbot ka commit>      # naya revert commit; history safe rehti hai
git push origin main
ssh ... "deploy boardroom"          # ~3-4 minute
```
Purana Boardroom code tag `boardroom-last-good` mein hai (`git show boardroom-last-good:backend/app/main.py`). `git reset --hard`/force-push mat karo: server `--ff-only` se pull karta hai.

---

## 5. Environment variables (chatbot)

| Variable | Kaam | Production mein |
|---|---|---|
| `DATABASE_URL` | Postgres (read-only connection) | haan (RDS). Behtar: ek read-only DB user. |
| `JWT_SECRET` | OS ke token verify karne ke liye, OS backend wala hi | haan |
| `AUTOROCKET_API_URL` | `https://autobackend.autorocket.in/api` (screens, company profile) | haan |
| `ASSEMBLYAI_API_KEY` | voice | haan (na ho to mic chhup jata hai) |
| `OPENAI_MODEL` | OpenAI wali companies ke liye model | optional (default gpt-4o) |
| `CLAUDE_MODEL` | Claude model | optional (default claude-sonnet-5-5) |
| `ANTHROPIC_API_KEY` | server ki Claude key (sirf demo/Render, ya company ki key na ho tab fallback) | production mein zaroori nahi |
| `FRAME_ANCESTORS` | iframe allow karne ke extra origins (autorocket.in pehle se) | optional |
| `RATE_LIMIT_PER_MIN` | per user (default 20) | optional |
| `PORT` | default 8000 | mat badlo |
| `DEMO_MOBILE`, `DEMO_PASSWORD`, `DEMO_ACCESS_KEY` | sirf demo | **production mein set nahi** |

Render (staging) mein ye teeno `DEMO_*` rehte hain (demo login ke liye) aur `ANTHROPIC_API_KEY`.

---

## 6. AutoRocket OS ki taraf (kuch badalna nahi)
- OS ka Boardroom page `GET /auth/boardroom-token` se token leta hai aur iframe `https://ai-boardroom.autorocket.in/workspace/<agent>?token=<JWT>` kholta hai (`NEXT_PUBLIC_AI_WORKSPACE_URL` + `/workspace/<agent>`). Agent keys: `cfo, accountant, coo, hr, sales, purchase, implementer, strategy, super`.
- Token claims: `userId, email, role, tenantId, name` + optional `agents`, `tally`, `companies`.
- AI key: Company Profile screen mein admin daalta hai, `Tenant.openaiApiKey` mein jaati hai. Chatbot sirf padhta hai.
- "All Companies": OS ke company switcher se. Us mode mein token mein `companies` list hoti hai.

---

## 7. Dikkat ho to (troubleshooting)

| Dikkat | Wajah | Kya karo |
|---|---|---|
| Chat: "Your company's AI key was rejected" | Company Profile ki key provider ne reject ki (purani/galat), ya OpenAI project ko model ka access nahi | Company Profile mein sahi key daalo, provider dashboard mein key active aur credit check karo. Chatbot 5 minute mein nayi key utha leta hai. |
| Chat: "AI is not set up for your company yet" | Company ki key hi nahi hai aur server pe `ANTHROPIC_API_KEY` nahi | Company Profile mein key daalo |
| Chat: "no credit left" | Provider account mein credit nahi | Provider billing |
| OS ke popup mein blank/"refused to connect" | `frame-ancestors` mein OS ka origin nahi | `FRAME_ANCESTORS` mein OS ka exact origin jodo, `restart boardroom` |
| Badi file ya lambi voice par 413 | Nginx ki default 1 MB limit | Nginx server block mein `client_max_body_size 70m;`, `nginx -t && systemctl reload nginx` |
| Mic nahi dikhta | `ASSEMBLYAI_API_KEY` set nahi | `setenv` + `restart` |
| "Invalid or expired token" | Token 2 ghante ka hai | OS se dobara kholo |
| `deploy` ne DEPLOY_FAILED_ROLLED_BACK diya | Naya build/health fail hua, kit ne purana wapas kiya | Server logs: `docker logs --tail 100 ai-boardroom` (Web Terminal), phir fix |
| Accountant: "one company at a time" | "All Companies" mode mein hai | OS mein ek company chuno aur dobara kholo |
| Screen ke numbers match nahi | Token ke role/company ki permission | `/api/chat` ka "Why this answer?" dekho, screen API ka source wahan likha hota hai |

---

## 8. Secrets aur suraksha (zaroori)
- Koi key/password git mein ya chat mein nahi. `.env` sirf server pe, `setenv` se, ek-ek naam.
- **Rotate karna baaki** (chat/screenshot mein aa chuke): Claude keys, RDS DB password, AssemblyAI key, OpenAI key, demo login ka password, `DEMO_ACCESS_KEY`.
- **`JWT_SECRET` abhi bhi published placeholder hai.** Iska matlab koi nakli token bana sakta hai. Jald rotate karo: OS backend aur is service mein ek saath (sab users logout honge), alag din, kam traffic mein.
- DB: abhi master user `postgres` hai. Chatbot code se read-only hai, par ek alag read-only Postgres role banana behtar hai.
- Chatbot kabhi DB mein write nahi karta, AutoRocket pe sirf GET karta hai.

---

## 9. Aage ke kaam (priority se)
1. ~~Botivate ki AI key~~ (ho gaya).
2. **"All Companies" ka live check:** OS mein org owner se "All Companies" chuno, chatbot kholo, ek sawal poocho (company-wise jawab + total dikhna chahiye), aur Accountant se "ek company chuno" message.
3. `JWT_SECRET` rotation aur baaki secrets.
4. Nginx `client_max_body_size 70m;` (badi attachments ke liye).
5. DB read-only role.
6. Report builder (CSV/Excel) aur flow charts, agar zaroori hon.
7. Real browser mein iframe + mobile ka ek poora check (abhi sirf tests aur smoke test hue hain).
