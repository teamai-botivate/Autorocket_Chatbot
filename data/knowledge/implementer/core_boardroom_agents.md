# AI Boardroom: agents and who may open them

Sources: backend_botivate_os src/features/auth/boardroomAgents.ts, src/features/settings/boardroomAccess, docs/AI_BOARDROOM_TOKEN_AND_CLAUDE_KEYS.md; frontend_botivate_os src/features/profile/shared/types/types.ts, src/features/settings/components/main_settings.tsx.

## Agents (menu AI Boardroom)
AI CFO (cfo), AI Accountant (accountant), AI COO (coo), AI HR Head (hr), AI Sales Head (sales), AI Purchase Head (purchase), AI Autorocket Implementer (implementer), AI Strategy Advisor (strategy), AI Super Agent (super).
- The AI Boardroom answers from the company's own data. It needs the company AI key (Company Profile).
- AI Accountant reads Tally books of one company at a time, only for users who hold a Tally page; in All Companies mode it is listed but asks the user to select a single company first.
- AI Autorocket Implementer (this agent) explains how to set up and run Autorocket and can look at the company's access configuration; it never changes anything.

## Who may open which agent
- SUPERADMIN: every agent.
- Department default: Settings > Access > Department Wise AI Agents maps agents to departments. Only cfo, accountant, coo, hr, sales and purchase can be mapped to a department. implementer, strategy and super are manual only (given per user).
- A user's default = union of the agents of the user's active departments (primary department plus UserDepartment rows).
- Per-user override: Profile > Permissions > (user) > AI Boardroom agents (menu keys ai-boardroom-<agent>): canAccess=true adds an agent, false removes it, no row = follow the department default.
- ADMIN with no ai-boardroom-* rows at all keeps all agents. A USER with no rows and no mapped department gets no agent.
- Users who end up with at least one agent also get the AI Boardroom menu item.
- The Boardroom login token carries the allowed agent list; an agent not in it is refused by the AI service even if the link is pasted.

## Where to click
- Map agents to departments: Settings > Access > Department Wise AI Agents.
- Give or remove one agent for one user: Profile > Permissions, choose the user, open the sidebar-menu part (AI Boardroom and its agents).
- Users who currently have no agent: the backend offers a list for administrators (endpoint boardroom-access/without-agents; the screen that shows it is not verified).
- Add the company AI key (OpenAI, or Claude whose key starts with sk-ant-): Profile > Company Profile > AI API Key (choose the provider, paste the key).

## Typical problems
- "User sees no AI Boardroom": no agent in effective list (no mapped department and no explicit rows), or the ai-boardroom menu is off.
- "User cannot open AI Accountant": needs the accountant agent AND a Tally page; in All Companies mode it asks to select a single company.
- "Agent says key invalid / no credit": the company AI key is wrong or the provider account has no credit; fix it in Company Profile.
