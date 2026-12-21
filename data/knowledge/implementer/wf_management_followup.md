# Management Follow-Up (escalation of overdue tasks) and Executive Assistance
Sources: EA_FollowUp_Demo/USER_MANUAL_MANAGER.md, backend_botivate_os/docs/EA_FOLLOWUP_DEMO.md, src/services/eaFollowUp/EaFollowUpService.ts, src/routes/eaFollowUp/eaFollowUp.routes.ts, src/routes/eaDashboard/*, frontend src/const/sidebar_const.tsx, src/hooks/useFilteredSidebar.ts, features/settings/components/main_settings.tsx, app/(dashboard)/(os_filed)/ea-dashboard/page.tsx

## What it is
Menu "Management Follow-Up" (/ea-follow-up). It escalates overdue tasks through a chain of people, for example Reporting Person (HOD) -> EA -> Director. It is a top-level menu, not a System: there is no System key and no section permission. It is OFF for every company until an ADMIN/SUPERADMIN switches it ON in the setup. It sits on top of Process Control and does not change the normal PC follow-up (see wf_process_control.md); it counts the overdue tasks of every system PC tracks (the setup can untick systems).

## Who is who
- Executive Assistant (EA) / HOD / Director: just names of steps. There is no special EA role or flag: any user can be a "step owner" because the administrator puts them in the chain. Their Designation (user profile) is shown next to their name in messages (e.g. "Rajesh Gupta (HOD)").
- Overdue user: employee whose oldest overdue task is at least "Escalate after" days old (default 7). One case per user.
- Reporting Person: read from a user-profile text field (Key Reporting Person, Reporting Person or HOD Name), matched to a user by name; the administrator must confirm the matches.

## How escalation works
1. When the oldest overdue task of a user reaches the threshold, a case opens at step/level 1.
2. The case stays with that step owner for that step's "Days". After that it moves to the next step automatically, whether or not a follow-up was sent. Sending a follow-up is recorded and delivered but does NOT extend the wait.
3. The last step stays "At final step" (never goes back to step 1). The case closes when the user is no longer overdue by the threshold.
4. Each follow-up reaches the overdue user in the name and designation of the current holder: in-app notification (title "<Name> (<Designation>) - Overdue follow-up", type EA_FOLLOWUP), PDF report ("From: ...") and WhatsApp.
5. Each person in the chain can switch "Automatic follow-up" ON; a daily job (after the company's check time, IST) then sends one AI-written follow-up per case per day in that person's name. The job also moves cases that ran out of days. Needs the Process Control worker running (server side).
6. Switching the feature OFF pauses everything (nothing shown, sent or moved); stored cases return when ON again.

## Two ways to define the chain (setup)
- Custom steps (Hierarchy based OFF): each step is either one specific person for everyone, or "Each user's Reporting Person" with a required fallback (skip the step, or send via a chosen person). Each step has Days. A person may appear in only one step.
- Hierarchy based (ON): chain built from Settings > Access > Designations: the designations above the user's designation, nearest first, become Level 1, 2, 3 ("Levels above the user", default 3; "Days per level", default 2). Same-department person first, else first by name; empty designations are skipped. If no chain can be found, the confirmed Reporting Person is Level 1; otherwise no case. Custom steps are kept when switching the switch.
- Setup also has: ON/OFF, "Escalate after (days overdue)" (default 7), "Daily check time (IST)", "Systems included", a Reporting persons card with "Import from profile", and a preview with warnings (users with no chain, e.g. designation not set). The Save button stays disabled (with a message) unless every fixed step has a person, every Reporting Person step has a fallback (and the fallback person is chosen), no person is in two steps, at least one system is ticked, and (when ON, hierarchy OFF) at least one step exists; in hierarchy mode Levels must be 1-10 and Days 1-60. The server re-checks the people, duplicates and fallbacks. A step that cannot act (nobody resolved, the person is the overdue user, or the person is no longer active) is skipped; if nobody can act the case is not opened. A user whose chain is empty gets no case.

Where to click (setup, ADMIN/SUPERADMIN only): Settings > Access > Management Follow-Up (/settings/ea-follow-up).
Where to click (work): top menu "Management Follow-Up". Page columns: user, overdue by system, overdue/oldest, current step owner, time left, last follow-up (Auto marks automatic), buttons "Follow up" (text box, AI draft, Send) and PDF, case history arrow, Step filter (admins).

## Before you start (checklist)
1. People in the chain have Designation filled in their profile.
2. For Reporting Person steps: profile field filled for each user, then Import from profile and confirm.
3. For Hierarchy based: Designations master filled (Settings > Access > Designations) and each user's designation matches it.
4. TAT/PC data exists (overdue comes from Process Control).
5. WhatsApp: a campaign for trigger system "Process Control", stage "Management Follow-Up", with an approved template and a connected WhatsApp account (created once on the WhatsApp Campaigns page). Without it only the in-app notification and the stored PDF are produced.
6. Optional: company AI key (Company Profile) for AI drafts; otherwise a fixed text is used and can be edited before sending.
Storage: everything is kept in the company's Tenant.systemConfig JSON (keys escalationChain, escalationState); no extra tables.

## Typical access problems
- User sees no "Management Follow-Up" menu: they are neither an ADMIN/SUPERADMIN nor a step owner in the saved chain (menu shown only to admins and people in the chain). Opening the URL directly gives "You are not a step owner in the Management Follow-Up chain".
- Only ADMIN/SUPERADMIN can open or save the setup (GET/PUT /config).
- Only the current holder (or an admin) can send a follow-up or open the PDF of a case.
- Page empty: the feature is OFF, or nobody reaches the threshold yet.
- A user never gets a case in hierarchy mode: designation empty or not in the master and no confirmed Reporting Person.

## Executive Assistance (menu "Executive Assistance", /ea-dashboard)
A separate top-level menu, not related to the escalation above. The page ("Executive Assistance") reads /ea-dashboard endpoints: summary, meetings, tasks, approvals, reports, follow-ups, announcements and reminders; it can create a meeting, announcement, reminder, task, coordination and report. It aggregates data from other modules (tasks, approvals, leave, meetings). Access is by the profile menu key "executive-assistance" granted per user on the Permissions page (SUPERADMIN always sees it). Detailed behaviour of each card: not verified in code.
