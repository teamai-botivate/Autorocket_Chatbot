# AI Boardroom ki jagah AutoRocket Chatbot lagana (same domain, Hostinger)

Written for: Prabhat and Shivam, jo Hostinger pe deploy karenge.
Status: **sirf plan.** Isme se abhi kuch bhi chalaya ya badla nahi gaya hai. Production (OS frontend, OS backend, Boardroom container) ko koi change nahi hua.

---

## 1. Ek line mein

`https://ai-boardroom.autorocket.in` pe abhi **AI Boardroom** (FastAPI, Docker, Hostinger) chal raha hai. Hum us domain ke peeche ka container badal denge, naya **autorocket_chatbot**. Domain, SSL, Nginx, AutoRocket OS ka frontend aur backend **waisa hi rahega.**

```
User -> AutoRocket OS (Next.js)
          |  GET /auth/boardroom-token   (OS backend, JWT 2 ghante, JWT_SECRET se sign)
          v
   iframe: https://ai-boardroom.autorocket.in/workspace/<agent>?token=<JWT>
          |
   Nginx + Certbot (Hostinger VPS 187.127.131.173)
          |  proxy_pass 127.0.0.1:8000   --->  [PURANA] container ai-boardroom
          |  proxy_pass 127.0.0.1:8010   --->  [NAYA]   container ai-chatbot     <-- cutover mein sirf ye line badlegi
```

**Isse OS ko kuch badalna nahi padta**, kyunki OS sirf teen cheezein karta hai: token leta hai, `/workspace/<agent>?token=...` iframe mein kholta hai, aur mic ki permission deta hai. Naya chatbot ye teeno cheezein samajh jaye, bas.

---

## 2. Abhi kaise connected hai (maine code padh ke dekha)

| Hissa | Kya hota hai | Kahan |
|---|---|---|
| OS backend | `GET /auth/boardroom-token` ek JWT deta hai, **2 ghante** ka. Payload: `userId, email, role, tenantId, name` aur optional `companies` (All Companies), `agents` (kaun se agents khul sakte hain), `tally` (pages + company ids). | `backend_botivate_os/src/features/auth/auth.controller.ts` (`getBoardroomTokenController`) |
| OS frontend | Card pe "Open" dabate hi token leta hai aur `NEXT_PUBLIC_AI_WORKSPACE_URL + /workspace/<agent> + ?token=` ek **iframe** mein kholta hai (`allow="microphone; camera; clipboard-write"`, sandbox mein `allow-same-origin`). "New Tab" button wahi URL naye tab mein kholta hai. | `frontend_botivate_os/src/app/(dashboard)/(system)/ai-boardroom/page.tsx` |
| Agent cards | `cfo, accountant, coo, hr, sales, purchase, implementer, strategy, super`. Kaun sa card dikhega ye OS ki permissions se tay hota hai (`/boardroom-access/me`). | same file, `boardrooms[]` |
| Boardroom (FastAPI) | `/workspace/{agent_key}` page deta hai, token `sessionStorage` mein rakhta hai aur URL se hata deta hai. Koi frame-block header nahi lagata. | `Autorocket_AI/backend/app/main.py`, `frontend/scripts/common.js` |
| Hostinger | Docker container `ai-boardroom`, `127.0.0.1:8000`, network `botivate_network`, `.env` file. Nginx + Certbot HTTPS. Deploy kit: `deploy boardroom`. | `Autorocket_AI/docker-compose.yml`, `HOSTINGER_DEPLOY.md`, `deploy/autorocket-deploy.sh` |
| DB | Same AWS RDS Postgres jo OS backend use karta hai. RDS ke security group mein VPS ka IP pehle se allowed hai. | `Autorocket_AI/CLAUDE.md` (Database section) |

---

## 3. Chatbot abhi kya karta hai aur kya kami hai

Chatbot token `?token=` se le leta hai (same JWT, same `JWT_SECRET`), aur role / company / screen access us user ke apne token se chalte hain. Par Boardroom ki jagah lene ke liye ye **gaps** hain. **Jab tak "Zaroori" wale band nahi hote, cutover mat karna.**

| # | Gap | Asar | Zaroori? | Kya karna hai (code change, baad mein) |
|---|---|---|---|---|
| G1 | Chatbot har response pe `X-Frame-Options: SAMEORIGIN` aur CSP `frame-ancestors 'self'` lagata hai. | OS (`app.autorocket.in`) ke iframe mein **khulega hi nahi** (blank / "refused to connect"). | **HAAN** | `app/main.py` ke `security_headers` mein ye do header hata ke CSP `frame-ancestors 'self' <OS ka origin>` karo. Origin env `FRAME_ANCESTORS` se aaye (comma separated), taaki code mein hardcode na ho. |
| G2 | `/workspace/<agent>` path chatbot nahi deta (404). Chatbot sirf `/#/agent/<key>` samajhta hai. | OS ka iframe URL toot jayega. | **HAAN** | `app/main.py` mein `GET /workspace/{key}` jodo jo `static/index.html` de, aur `static/app.js` ka `route()` path se agent chune (hash wala rasta bhi chalta rahe). |
| G3 | `implementer` agent chatbot mein nahi hai (OS mein card hai). | Us card pe "Open" karne par agent nahi milega. | **HAAN (faisla chahiye)** | Teen raaste: (a) OS mein wo card chhupao (OS production change), (b) chatbot mein `implementer` agent banao (knowledge `Autorocket_AI/backend/knowledge/implementer/*.md` se, nayi likhai), (c) `implementer` ko Super agent pe map karo (kam sahi). **Suggestion: (b)**, ya jab tak na ho, (a). |
| G4 | Token ka `agents` claim chatbot ignore karta hai. | OS jis user ko CFO nahi deta, wo direct URL (`/workspace/cfo?token=`) se kholega to khul jayega. | **HAAN** | `agents.allowed_for()` ko token ke `agents` claim se **intersect** karo (claim hai to wahi list, claim nahi to abhi wala rule). `can_use()` bhi isi se. Boardroom ke `_agent_allowed` jaisa. |
| G5 | `tally` claim (Tally pages + company ids) aur `companies` (All Companies) chatbot nahi samajhta. | Accountant ka SQL poore tenant ke Tally data pe chalta hai, user ko jo company allowed nahi wo bhi dikh sakti hai. | **HAAN** (Accountant ke liye) | Jab tak ye nahi banta: Accountant sirf ADMIN/SUPERADMIN ke liye (abhi bhi aisa hi hai), aur Boardroom jaisa: `companies` claim ho (All Companies mode) to Accountant mana kare ("ek company select karo"). Poora fix: `tally.companyIds` ke hisaab se `TallyCompany`/voucher filter (Boardroom ka `tally_guard.py` dekho). |
| G6 | Chats browser ke `localStorage` mein hain, **user ke hisaab se alag nahi**. | Ek hi computer pe doosra user login kare to pichle user ki chats dikh jayengi. | **HAAN** (shared computers) | Storage key mein `userId` (token se) jodo; token badalne par purani chats chhupao. Optional: parent ka `postMessage({type:"autorocket:logout"})` sunke chats hata do (Boardroom aisa karta hai; OS frontend abhi ye message bhejta nahi dikha, to optional). |
| G7 | Boardroom har company ki **apni** key use karta tha (`Tenant.openaiApiKey`, tenant ka bill). Chatbot **ek global** `ANTHROPIC_API_KEY` use karta hai. | Saare tenants ka Claude kharcha Botivate ke account pe aayega (~$0.03 per sawal). | Faisla | Business faisla: Botivate kharcha uthayega ya tenant-wise key (code change bada). Tab tak rate limit `RATE_LIMIT_PER_MIN` aur Anthropic spend limit lagao. |
| G8 | Chatbot ke paas `/health` hai (`{"ok":true}`). Boardroom ka `{"status":"ok"}`. | Deploy kit sirf HTTP 200 dekhta hai, to chalega. | Nahi | Kuch nahi. |
| G9 | Demo login (`DEMO_MOBILE`, `DEMO_PASSWORD`, `DEMO_ACCESS_KEY`). | Production mein agar set rahe to bina token ke koi bhi page kholke owner ban jayega. | **HAAN** | Hostinger `.env` mein ye teen **set mat karna**. |
| G10 | DB user. | Chatbot read-only hai (code se bhi), par asli suraksha DB user se hoti hai. | Zaroori nahi, par bahut behtar | RDS pe ek **read-only Postgres role** banao (sirf `SELECT`), `DATABASE_URL` mein wahi do. |

**Jo already theek hai (Boardroom ke barabar ya behtar):** JWT verify (same secret), company-wise data (har query pe tenant filter), role tiers (Organization owner / Admin / User), screen numbers, voice (AssemblyAI), attachments, PDF report, mobile UI.

---

## 4. Plan: bina downtime ke badalna (blue/green)

Idea: naya container **alag port (8010)** pe chalao, test karo, phir Nginx ki ek line (`8000` -> `8010`) badal do. Purana container band nahi karte, rollback = wo line wapas.

### Step 0. Pehle (laptop pe, code)
1. Branch `perf/speed-optimization` aur `feature/org-roles-voice-attachments-pdf` ko `main` mein merge karo.
2. Upar ke **G1, G2, G4, G5, G6** (aur G3 ka faisla) naye branch `feature/boardroom-replacement` mein banao, tests chalao, `main` mein merge karo. (Ye abhi nahi kiya hai. Bolo to main karunga.)
3. Secrets rotate karo (jo chat mein paste hue the: Claude key, RDS password, `JWT_SECRET` placeholder, AssemblyAI key). **`JWT_SECRET` ya DB password badalne se production OS ke sab users logout honge**, to ye alag, sahi waqt pe karo.

### Step 1. Hostinger pe code laana (Hostinger Web console ya SSH)
```bash
cd /root/projects
git clone git@github.com:teamai-botivate/Autorocket_Chatbot.git autorocket-chatbot
```
Repo private hai, to VPS ko **read-only deploy key** chahiye (jaise Boardroom ke liye `/root/.ssh/gh_boardroom` hai). GitHub: repo -> Settings -> Deploy keys -> naya key (read-only). VPS pe `ssh-keygen -t ed25519 -f /root/.ssh/gh_chatbot -N ""`, public key GitHub mein daalo, phir:
```bash
cd /root/projects/autorocket-chatbot
git config core.sshCommand "ssh -i /root/.ssh/gh_chatbot -o IdentitiesOnly=yes"
git checkout main && git pull --ff-only
```

### Step 2. Docker compose (naya file, repo ke bahar ya repo mein `docker-compose.hostinger.yml`)
```yaml
services:
  ai-chatbot:
    build: .
    container_name: ai-chatbot
    restart: unless-stopped
    env_file:
      - .env
    environment:
      PORT: "10000"
    ports:
      - "127.0.0.1:8010:10000"     # sirf localhost, public nahi
    networks:
      - botivate_network
networks:
  botivate_network:
    external: true
```
Chatbot ka Dockerfile pehle se `$PORT` (default 10000) pe sunta hai, ek uvicorn worker, non-root user. Is repo ke `Dockerfile` mein kuch badalna nahi.

### Step 3. `.env` banana (`/root/projects/autorocket-chatbot/.env`)

| Variable | Value | Kahan se |
|---|---|---|
| `ANTHROPIC_API_KEY` | nayi Claude key | Anthropic Console (chat mein paste mat karna) |
| `DATABASE_URL` | RDS ka URL | Boardroom ke `.env` wala hi (ya naya read-only user) |
| `JWT_SECRET` | **OS backend wala hi** | Boardroom ke `.env` se |
| `AUTOROCKET_API_URL` | `https://autobackend.autorocket.in/api` | same |
| `CLAUDE_MODEL` | `claude-sonnet-5-5` | |
| `ASSEMBLYAI_API_KEY` | AssemblyAI key | Boardroom ke `.env` wali (ya nayi) |
| `RATE_LIMIT_PER_MIN` | `20` (zaroorat ho to badhao) | |
| `FRAME_ANCESTORS` | OS ka origin, jaise `https://app.autorocket.in` | G1 ke baad. OS ka sahi domain Prabhat confirm kare. |
| `DEMO_MOBILE`, `DEMO_PASSWORD`, `DEMO_ACCESS_KEY` | **SET MAT KARNA** | G9 |

Deploy kit se values chat mein paste kiye bina copy kar sakte ho (ek-ek naam):
```powershell
# Boardroom se value padho aur seedha chatbot mein daalo (value screen pe nahi aati)
ssh -i $env:USERPROFILE\.ssh\hostinger_deploy -o IdentitiesOnly=yes root@187.127.131.173 "getenv-raw boardroom JWT_SECRET"
```
Dhyan: `getenv-raw` value print karta hai, to ye command apne hi terminal mein chalao aur kahin paste mat karo. `setenv` ke liye chatbot ko pehle deploy kit mein add karna padta hai (Step 7).

### Step 4. Build aur start (purana container chalta rahega)
```bash
cd /root/projects/autorocket-chatbot
docker compose -f docker-compose.hostinger.yml build
docker compose -f docker-compose.hostinger.yml up -d
curl -s http://127.0.0.1:8010/health        # {"ok":true}
docker logs --tail 50 ai-chatbot            # koi error nahi
```
Local pe docker nahi chalana, ye sab sirf Hostinger pe.

### Step 5. Test subdomain pe asli token se jaanchna (production ko chhue bina)
1. DNS mein `chat-test.autorocket.in` ka A record `187.127.131.173` pe.
2. `/etc/nginx/sites-available/ai-chatbot-test` (Boardroom ke block jaisa, bas port aur naam badlo):
```nginx
server {
    listen 80;
    server_name chat-test.autorocket.in;
    location / {
        proxy_pass http://127.0.0.1:8010;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_buffering off;            # SSE streaming ke liye zaroori
        proxy_cache off;
        chunked_transfer_encoding on;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 300s;
        proxy_connect_timeout 75s;
        client_max_body_size 30m;       # attachments ke liye (4 files x 5 MB base64)
    }
}
```
```bash
ln -s /etc/nginx/sites-available/ai-chatbot-test /etc/nginx/sites-enabled/
nginx -t && systemctl reload nginx
certbot --nginx -d chat-test.autorocket.in
```
3. Asli token lene ke liye OS mein login karo, browser DevTools -> Network -> Boardroom pe koi agent "Open" karo, `boardroom-token` ka response copy karo. Phir naye tab mein:
   `https://chat-test.autorocket.in/workspace/cfo?token=<wo token>`
   (Token 2 ghante chalta hai. Token kisi ko bhejna nahi, ye us user ka login hai.)

### Step 6. Test checklist (har ek pass hona chahiye)
- [ ] ADMIN/SUPERADMIN token: saare allowed agents khulte hain, jawab aate hain, numbers AutoRocket screen se match karte hain.
- [ ] USER token: CFO aur Accountant nahi khulte; salary/bank sawal par mana; SQL text nahi dikhta.
- [ ] Token ke `agents` claim se bahar wala agent direct URL se **nahi** khulta (G4).
- [ ] "All Companies" mode ka token: Accountant company select karne ko kehta hai (G5).
- [ ] Doosre user ka token: pehle user ki chats nahi dikhti (G6).
- [ ] Expired token: "Please open AI Chat again from AutoRocket" dikhta hai.
- [ ] Voice (mic), attachment (PDF/Excel/image), PDF report chalte hain.
- [ ] Mobile aur tablet pe theek dikhta hai.
- [ ] **Iframe test:** OS ke page pe DevTools Console mein ek test iframe is URL se banake dekho, ya cutover ke 1st minute mein asli OS se (rollback ready rakhna). Blank aaye to G1 adhoora hai.
- [ ] 20 sawal ke baad bhi streaming bina atke chalti hai (Nginx buffering off).
- [ ] RDS pe error nahi, Anthropic dashboard mein kharcha dikh raha hai.

### Step 7. Deploy kit mein `chatbot` jodna (ek baar, Hostinger Web console se)
Deploy script ka forced-command key khud script nahi badal sakta, to console se `/root/autorocket-deploy.sh` mein `case` mein ek line jodo (Boardroom/guider ke baad):
```bash
  chatbot)   DIR="$ROOT/autorocket-chatbot";  HEALTH="https://chat-test.autorocket.in/health"; CONTAINER="ai-chatbot" ;;
```
Aur script mein `docker compose` ko `-f docker-compose.hostinger.yml` dena hoga (ya compose file ka naam `docker-compose.yml` rakho, simple). Cutover ke baad `HEALTH` ko `https://ai-boardroom.autorocket.in/health` kar do. Fir se: `deploy chatbot`, `status chatbot`, `restart chatbot`, `setenv chatbot NAME`.
Dhyan: cutover ke baad `deploy boardroom` **mat chalana**: uska health check ab naye chatbot ko hit karega.

### Step 8. Cutover (kam traffic ke waqt, 5 minute)
1. Boardroom ka Nginx file: `/etc/nginx/sites-available/ai-boardroom`. Backup lo:
   `cp /etc/nginx/sites-available/ai-boardroom /root/ai-boardroom.nginx.bak`
2. Us mein **sirf ek line** badlo: `proxy_pass http://127.0.0.1:8000;` -> `proxy_pass http://127.0.0.1:8010;`, aur `client_max_body_size 30m;` jodo.
3. `nginx -t && systemctl reload nginx`
4. Turant check: `curl -s https://ai-boardroom.autorocket.in/health`, phir OS se ek agent kholo (CFO, Sales), ek sawal pucho. Voice aur PDF ek baar.
5. DNS, SSL, Certbot, OS frontend, OS backend: **kuch nahi badalna.**

### Step 9. Rollback (agar kuch bhi galat dikhe)
```bash
cp /root/ai-boardroom.nginx.bak /etc/nginx/sites-available/ai-boardroom
nginx -t && systemctl reload nginx
```
10 second mein purana Boardroom wapas, kyunki uska container band hua hi nahi.

### Step 10. Safai (3-7 din theek chalne ke baad)
- Purana container: `cd /root/projects/ai-boardroom && docker compose stop` (delete mat karna, kuch hafte rakho).
- Test subdomain `chat-test.autorocket.in`: Nginx se hata do, DNS record hata do.
- Render wala chatbot service: band karo ya sirf staging rakho (usme demo login off karo).
- `CLAUDE.md` / docs update karo: ab `ai-boardroom.autorocket.in` pe chatbot chal raha hai.

---

## 5. User ko kya badla dikhega
- Naya look (Boardroom jaisa layout, naye features: voice record-aur-transcribe, attachments, PDF report, access panel).
- Purani Boardroom chats **nahi dikhengi** (alag storage key). Wo delete nahi hui, bas naya app unhe padhta nahi.
- AI jawab ke saath "Basis:" line aur "Why this answer?" panel.
- Voice ab "mic dabao, bolo, dobara dabao, text ban jata hai" (live typing nahi), 3 se 6 second lagte hain.

## 6. Risk aur faisle (Prabhat ko tay karne hain)
1. **G3 implementer agent:** (a) card chhupao, (b) naya banao, (c) mapping. Mera suggestion (b).
2. **G7 kharcha:** Botivate ek key ka kharcha uthayega ya tenant-wise key. Tab tak Anthropic mein monthly spend limit lagao.
3. **G5 Tally ke company-wise rules:** pehle sirf admins ko Accountant, phir poora fix.
4. **OS ka exact origin** (`FRAME_ANCESTORS`): `app.autorocket.in` hai ya kuch aur, confirm karo.
5. **DB read-only role** banane ka kaam (Shivam/AWS).
6. Secrets rotate karne ka waqt (production logout ke saath).
7. Cutover ka din aur waqt (kam traffic).

## 7. Kaun kya karega
| Kaam | Kaun |
|---|---|
| G1, G2, G4, G5, G6 ka code (naya branch) | Claude (aap "haan" bologe tab) |
| Branches `main` mein merge | Prabhat |
| Deploy key, clone, `.env`, Docker, Nginx, Certbot, DNS | Prabhat / Shivam (Hostinger console) |
| RDS read-only role | Shivam |
| Anthropic key aur spend limit | Prabhat |
| OS frontend/backend | **Koi change nahi** (G3 (a) chuno to ek card chhupana) |

## 8. Jo maine check nahi kiya
- Hostinger ka asli Nginx file aur Boardroom ka `.env`: mere paas server ka access nahi, ye doc repo ke `HOSTINGER_DEPLOY.md` aur `deploy/` se bana hai. Server pe asli file dekh lena (khaaskar `server_name`, SSL block aur `proxy_pass`).
- OS frontend ka `NEXT_PUBLIC_AI_WORKSPACE_URL` ka asli value aur OS ka production domain.
- Asli AutoRocket token se poora flow (chatbot ke tests nakli token se hain).
