# Message for the AutoRocket OS developer (AI Boardroom page)

Written for: the developer who deploys `frontend_botivate_os`. Copy the block below.

```
Hi,

AI Boardroom ka chat (jo iframe me khulta hai) ab naya AutoRocket Chatbot hai. URL wahi hai
(https://ai-boardroom.autorocket.in/workspace/<agent>?token=<JWT>), token wahi hai
(/auth/boardroom-token), permissions (agents / tally / companies claims) wahi hain.
Isliye OS me KUCH BHI badle bina sab chalega. Neeche ke changes optional hain, par UX behtar karte hain.
File: src/app/(dashboard)/(system)/ai-boardroom/page.tsx

NAYA KYA HAI (chat ke andar):
- Left sidebar: saare agents hamesha dikhte hain + saari chats (har chat pe agent ka naam/icon)
- Voice (mic), file attach (PDF/image/Excel/CSV, 50 MB), "PDF report", Copy / Regenerate
- Super Agent bata deta hai ki wo kis department agent se pooch raha hai
- "implementer" card ab kaam karta hai
- Company ki AI key (Company Profile, Tenant.openaiApiKey, Claude ya OpenAI) wahi use hoti hai jo pehle hoti thi
- "All Companies" mode (token ka companies claim) company-wise jawab + total deta hai

RECOMMENDED OS CHANGES (chhote):

1) Modal bada karo. Naye chat me 272px ka sidebar hai, to ~1000px+ chaudai chahiye.
   Abhi: className="... max-h-[95vh] max-w-6xl ..."   (modal ka andar wala div)
   Karo:  className="... max-h-[94vh] max-w-[1280px] ..."

2) Dohri title: chat ke andar ab apni top bar me agent ka naam hai. OS modal header me
   "AI Boardroom — Chat & Consult" wali second line hata do ya agent ka naam hi rakho (dono jagah naam nahi).

3) Dark mode: chat light/dark dono support karta hai. OS ka theme pass karo:
   - iframe url me: `${boardroom.workspaceUrl}?token=${encodeURIComponent(token)}&theme=${resolvedTheme}`  ('dark' | 'light')
   - theme badalne par:
       iframeRef.current?.contentWindow?.postMessage(
         { type: 'autorocket:theme', theme: resolvedTheme },
         process.env.NEXT_PUBLIC_AI_WORKSPACE_URL!,
       );
   (iframe pe ref lagana padega. Agar OS next-themes use karta hai to `resolvedTheme` wahi hai.)

4) Logout par chat ki session saaf karne ke liye, logout se pehle:
       iframeRef.current?.contentWindow?.postMessage(
         { type: 'autorocket:logout' },
         process.env.NEXT_PUBLIC_AI_WORKSPACE_URL!,
       );
   (Chat apne aap token aur chats hata deta hai. Ye bhi optional hai.)

5) iframe attributes jaise hain rakho: allow="microphone; camera; clipboard-write" aur sandbox me
   allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox allow-downloads.
   Bas `allow-modals` bhi jod do (PDF report print window ke liye).

6) Token 2 ghante ka hota hai. Modal 2 ghante se zyada khula rahe to chat "OS se dobara kholo" bolta hai.
   Simple fix: modal khulne par har baar naya token (aap already karte ho, openAgent me). Kuch badalna nahi.

OPTIONAL (idea, mock-up dekh lo):
- OS page pe upar ek "Ask anything" box + agent pills (agent chune bina seedha sawal). Mock-up:
  docs/ui-templates/dir3c-soft-modern-sidebar.html (Screen 1 tab) in repo teamai-botivate/Autorocket_Chatbot.
  Iske liye chat me `?q=<sawal>` support hum jod denge, bas bol do.
- Cards pe live numbers (jaise "27 employees") chahiye to ek chhoti stats API OS side se deni padegi.

TEST (aapke deploy ke baad):
- Har agent ka card kholo (CFO, Accountant, COO, HR, Sales, Purchase, Implementer, Strategy, Super) popup me chalta hai.
- "New Tab" button naye tab me chalta hai.
- ADMIN aur ek normal USER dono se: USER ko CFO/Accountant nahi dikhna chahiye (OS ki permission se).
- Dark mode toggle (agar point 3 kiya) aur logout (point 4).

Koi dikkat ho to batana.
```

## Why each point
| # | Why | Required? |
|---|---|---|
| 1 | The chat now has a 272px sidebar (agents + chats); under ~1000px wide it turns into a drawer | recommended |
| 2 | The chat has its own top bar with the agent name, so the OS header repeats it | optional |
| 3 | OS dark mode would otherwise show a light chat (`?theme=` is read once, `autorocket:theme` updates it live) | optional |
| 4 | Clears the chat's token and chats on OS logout (the chat also keeps chats per user, so another user never sees them) | optional |
| 5 | The PDF report opens a print window | recommended |
| 6 | No change | none |
