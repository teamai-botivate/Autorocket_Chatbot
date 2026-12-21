# Process Control (PC) - setup and use
Sources: backend_botivate_os/docs/PC_AI_FOLLOWUP.md, docs/PC_OVERDUE_PDF_REPORT.md, src/services/processControl/{pendingItemsRegistry,ProcessControlService,SystemsStagesService}.ts, src/routes/processControl/processControl.routes.ts, prisma/schema.prisma (UserPermission, TatRule), frontend src/const/sidebar_const.tsx, src/hooks/useFilteredSidebar.ts, features/profile/createUser/components/PermissionSelector.tsx, app/(dashboard)/(os_filed)/pc/page.tsx

## What PC is
PC is a top-level menu ("PC", /pc), not a System. It does not hold data of its own: it reads the pending work of the other systems and shows what is stuck or late. Two views on the page: **System View** (systems and stages, with On Track / Delayed / Critical / Completed status) and **User-wise Report**. Systems and Stages (read-only map of who is responsible per stage) is at Owner Dashboard & Today Reports > Systems & Stages (/owner-dashboard/systems-stages).

Where to click: top menu "PC".

## What PC tracks (PC-trackable sections)
Only sections that have a pending-item source in code (TRACKED_SECTION_KEYS). Dashboards, reports, calendars, planners, master data and entry-point pages (Purchase Indent, O2D Order/Material Return, Leads, New Complaint, Store FMS Create Indent) are not tracked. Tracked systems (section keys):
- checklist_delegation: unique_task, assign_task, delegation, approval_pending
- maintenance_pro: schedule_maintenance_jobs, repair, admin_approval
- purchase (all purchase stage sections), order_to_dispatch (check_delivery ... return_of_material), store_fms (department_indent_approval ... bill_not_received)
- lead_to_order: call_tracker, pending_quotation, enquiry_tracking
- complaint_tracker: assign_complaint, tracker, verification, document_verification
- hr_fms: job_vacancy, employee_enquiry, after_joining_work, after_leaving_work, leave
- work_order, mom_system (meetings, mom, follow_ups, planner), production_planning (pending_checks, job_cards, actual_production, lab_test_1, tally), doc_submanager (doc_renewal, sub_renewal, sub_approval, sub_payment, request_foreclosure, collect_noc), payment_workflow (payment_approval, make_payment, tally_entry, freight_payment), asset_management (all_assets)
- repair_system is hidden from PC (PC_HIDDEN_SYSTEM_KEYS).
Overdue = at least one full day late (delayDays >= 1). The due date comes from the TAT rule of the stage; if no TatRule is configured it falls back to the item's creation date (comment in ProcessControlService). So configure TAT first: Settings > Operations > TAT Manager (/settings/tat-manager; TatRule = system + section + stage + duration).

## PC Incharge (UserPermission.isPcIncharge)
- A per-user, per-section flag set on the Permissions grid (Profile > Create User, and the Permissions page): column "PC Incharge" next to Read/Write/Delete. It is clickable only for PC-trackable sections.
- NOT allowed (greyed out): assignee-backed systems (checklist_delegation, maintenance_pro: every task already has its own owner), and hr_fms after_joining_work / after_leaving_work / leave, and asset_management all_assets. A flag saved before a section became non-trackable is ignored.
- Who it is: the person accountable for that stage. In code it is shown in Systems & Stages as "PC Incharge" next to "Responsible" (users with Write on the section, SUPERADMIN excluded) and "Executive" (the "Alternative User" set on the grid). The schema comment says the flag is "stored only for now": nothing else in the services reads it (not verified beyond a code search).

## Follow-up (manager to employee)
- In the PC drill-down of a stage, ADMIN / SUPERADMIN can send a message on a pending item (POST .../messages). Manual send is an in-app notification only (no WhatsApp).
- "AI" button next to the message box: writes a draft only; the manager edits and sends. Needs the company's own AI key (Company Profile; OpenAI key or Claude key starting sk-ant-). Without a key, no draft (reason no_key).
- For non-assignee systems the message goes to users with Write on the section (SUPERADMIN excluded); for Checklist it goes to the item's assignee.

## Automatic daily follow-up + overdue PDF
- The automatic follow-up IS the company's WhatsApp campaign "Task Summary Report" (event PROCESS_CONTROL_STAGE_CHANGED, daily). The PC page has an ON/OFF switch and a send-time picker (IST) that read and write that campaign's isActive and time. ADMIN / SUPERADMIN can change them. PC cannot create the campaign: it must exist first on the WhatsApp Campaigns page and needs an approved template (with reportPdfUrl document header) and a connected WhatsApp account.
- When the campaign is due, a PDF per user is built (A4, overdue items only, recurring Checklist tasks merged into one row), an in-app notification "PC_OVERDUE_SUMMARY" goes to every user with overdue tasks, and WhatsApp (template + PDF) only to users with a mobile number. Users with zero overdue tasks get nothing.
- Who gets which items: checklist_delegation and maintenance_pro = the item's own assignee; every other system = every active non-SUPERADMIN user with Write on the section (the same item can appear in several PDFs).
- AI wording (gpt-4o-mini, company's own key): short note in Hinglish, task lines in English; numbers must match the database or the AI text is dropped and the database text is used. If AI fails nothing is delayed. On quota/invalid key, ADMIN/SUPERADMIN get one in-app alert per day (PC_AI_KEY_ALERT).
- PC shows the automatic message in the "Sent Message" column tagged "AI" and the per-user delivery status (PDF / notification / WhatsApp handed over).
- Env switches (server side, not user settings): PC_REPORT_GENERATOR_ENABLED, PC_REPORT_AI_ENABLED (default true).

## Configure first (checklist for the implementer)
1. Systems enabled for the company and the people given the sections (Permissions page).
2. TAT rules for the stages (Settings > Operations > TAT Manager), else due date = creation date.
3. Write permission for the people who do the work; PC Incharge for the accountable person per tracked section.
4. Menu "PC" granted to the people who should see it (Permissions page > sidebar menus, key "pc"); "Systems & Stages" is under the Owner Dashboard menu key.
5. For automatic follow-up: AI key in Company Profile (optional), WhatsApp account + approved template + "Task Summary Report" campaign, then switch ON in PC.

## Typical access problems
- User does not see "PC" in the menu: the profile menu "pc" is not granted (SUPERADMIN always sees it).
- PC Incharge box greyed out: the section is not PC-trackable (see lists above).
- Manager has no "AI"/send buttons: those need ADMIN or SUPERADMIN role (route restrictTo).
- Automatic follow-up switch says the campaign is missing: no "Task Summary Report" campaign exists yet.
- A user gets no daily report: no overdue item for them, or no mobile (notification only), or the campaign has notifyUserIds that excludes them.
