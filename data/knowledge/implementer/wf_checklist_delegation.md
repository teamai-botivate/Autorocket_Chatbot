# Checklist & Delegation (system key: checklist_delegation)
Sources: Guider_AutoRocket/knowledge_base/checklist-delegation/*.md and common/leave-requests.md, backend_botivate_os/src/features/permissions/permissions.service.ts, src/features/permissions/systemAccess.service.ts, src/routes/checklist_delegation/{index,occurrenceRoutes.routes,checklistGuards}.ts, src/repositories/checklist_delegation/{EngineService,identityScope,LeaveTaskTransferService}.ts, src/engine/maintenanceAvailability.ts, prisma/schema.prisma (User, HrLeave, Holiday, WorkingDayCalendar), frontend src/const/sidebar_const.tsx, src/utils/sidebarFilter.ts, features/profile/createUser/components/CreateUserForm.tsx

## Menu and sections
Where to click: top menu "Systems" > "Checklist & Delegation" > one of:
- Dashboard (section dashboard): stats, charts, today's and upcoming tasks.
- Unique Task (unique_task): "Task Management" admin table of all tasks, including Excel import for bulk creation.
- Assign Task (assign_task): form "Assign New Task".
- Delegation (delegation): inbox of one-time tasks and tasks transferred to you; transfer, extend, skip.
- Checklist (checklist): day-to-day recurring task occurrences; Done / Not Done / Transfer, then "Submit All".
- Approval Pending (approval_pending): admin approves or rejects submissions and transfer requests.
A Calendar section (calendar) exists in the permission list but has no sidebar entry. The sidebar URL segment is spelled "checklist&deligation" (a code typo).

## Concepts
- Task = master definition (title, description, doer, department, Frequency). Frequency One Time = Delegation-type (one-off); any other frequency (Daily, Alternate Days with a gap in days, Weekly, Fortnightly, Monthly, Quarterly, Half Yearly, Yearly, Running Hours, Meter Based) = Checklist-type (recurring).
- Occurrence = one scheduled instance of a recurring task. A nightly job (midnight) generates upcoming occurrences, so nobody re-creates recurring tasks.
- "Delegation" also means transfer: handing an assigned occurrence to another person.

## How tasks flow
1. Create/assign. Where to click: Systems > Checklist & Delegation > Assign Task. Fill Department, Doer Name, Frequency, Task Title and Description (max 500), optional Reference (link, image, PDF, video, voice note), Time and Start/Target Date, optional Reminders and "Req. Attachment". Buttons: Assign Task, or Add to List then Assign All, Save Draft (local only), Clear Form. If the doer has upcoming approved leave a banner warns and links to the leave schedule. Bulk: Unique Task > Import from Excel.
2. Complete. Checklist page: per row choose Done (Not Done and Transfer are admin-only), add Remarks, Submit All. Not Done needs a Remark and is saved as SKIPPED (the occurrence ends there, it does not come back); if "Req. Attachment" was set, an image is required for Done. Delegation page: Mark Complete (Done, or Extend - admin only - with a new date later than now plus a reason; Extend keeps the task with the same person as PENDING on the new date), or Skip with a required reason (SKIPPED, ends).
3. Approve. EVERY Done (backend completeOccurrence has no admin shortcut) goes to "Awaiting Approval" (status COMPLETED, no approval stamp yet). An ADMIN/SUPERADMIN approves or rejects on Approval Pending (routes admin/:id/approve and /reject are restrictTo ADMIN, SUPERADMIN). Approve = final status COMPLETED, or COMPLETED_LATE if it was submitted after the occurrence deadline. Reject (the page asks for a reason) puts the occurrence back to PENDING with the completion cleared, so the doer must do it again; the doer gets the notification "Task Rejected - Action Required". Rejection shows date, rejecter and notes in Task Details.
4. Transfer (admin only). On the Checklist or Delegation page an ADMIN/SUPERADMIN picks "Transfer to", a reason and a scope: SINGLE (one occurrence), PERMANENT (whole series, cannot be cancelled later) or TEMPORARY (till an end date). It applies at once: there is NO approval step (POST /delegations is restrictTo ADMIN, SUPERADMIN and the delegation is created as ACCEPTED). One-time tasks cannot be transferred ("One-time tasks cannot be transferred"), and the new owner must not be on approved leave in that period. A transferred row is shown as "View Only" for the old owner. A non-permanent transfer can be cancelled by an admin and the occurrence returns to the original owner. (Approval Pending still contains old UI for "transfer requests", but the backend no longer creates them.)
5. Admin Reply on a row: message shown to the assignee.

## Weekend, holidays, working days, leave (engine)
- Holidays: Settings > Operations > Holidays (/settings/holidays), per company, optionally yearly. Working-day exceptions (WorkingDayCalendar, a date that counts as working although it is a weekend or off day) are kept on the page "Working Days" (/settings/working_days). It exists as a route but has no tab in the Settings menu list, so open it by URL.
- Weekend off per employee: field "Weekend Off" (multi-day, weekendOffDays) on the user. Where to click: Profile > Create User (new user) or Profile > Manage Users > edit user. In multi-company mode it is set per company from that company's Edit User screen.
- Per task "holiday action": SKIP, SHIFT_NEXT, SHIFT_PREV or KEEP. The assign form default (assignTaskApi) is SKIP for Daily and SHIFT_NEXT for other frequencies. A shifted date must be free of holidays, non-working days and the assignee's leave. SKIP leaves a SKIPPED audit record.
- Doer on leave: there is NO automatic transfer. When an approver approves (or part-approves) a leave on Systems > HR FMS > Ticket (/hr/leave) and the person has tasks on those dates, the approval is blocked until the approver has decided EVERY affected task (LeaveService.updateLeaveStatus + LeaveTaskTransferService): Transfer to someone (the user's "Backup Assignee", User.backupAssigneeId, is only the suggested default, and the new person must not be on leave), Don't transfer (the doer keeps the task; it is only flagged with the leave), or for one-time tasks Extend (new due date). A rejected leave changes nothing. HrLeave.taskTransferStatus is set to PENDING_DECISION during the review and RESOLVED after the decisions are applied; the schema comment also mentions AUTO_TRANSFERRED but no code sets it.
- Leave delegation screen: Systems > HR FMS > "Task Delegation" (/checklist&deligation/leave-management, page "Leave Management & Delegation"): lists tasks of people on leave and lets admins delegate (bulk) or mark "Don't Transfer" (SKIPPED) per date.
- Background jobs (checklist worker, IST): 00:00 generate the upcoming occurrences, 00:05 resume paused tasks, every 15 min mark past recurring occurrences OVERDUE and fire escalation-policy notifications, hourly handle expired delegations, every 30 min SLA breach check, every 5 min the WhatsApp Daily Task Reminder campaigns.
- Grace period: the backend grace-period routes are commented out in routes/checklist_delegation/index.ts and the frontend notes it is disabled. Do not promise a grace-period feature.

## Access rules specific to this system
- Every employee sees and works their OWN checklist/delegation tasks, in every company they belong to, whatever the Permissions page says: the sidebar adds Dashboard, Checklist and Delegation as baseline (withBaselineChecklistAccess) and the server opens the personal endpoints (occurrences/checklist today, history, sidebar-counts, submit, complete, skip, start) to any signed-in user.
- Permission (Read/See on the section) plus an admin role decides whose tasks you see: "All Tasks" vs "My Tasks" tabs are for ADMIN/SUPERADMIN who also hold the Checklist permission. Unique Task, Assign Task and Approval Pending need their own section grants; Approve/Reject/Admin Done/Extend/Admin Reply need role ADMIN or SUPERADMIN.
- Section guards are always enforced (cdAccess), not log-only.
- Granting: Profile > Create User or Permissions page, system "Checklist & Delegation", per section Read/Write/Delete.

## Setup order for the implementer
1. Departments and users (with department, Weekend Off, Backup Assignee). 2. Holidays and working-day exceptions. 3. Grant sections (Assign Task and Approval Pending to managers). 4. Create tasks (Assign Task or Excel import). 5. Optionally use PC to watch overdue Checklist tasks (see wf_process_control.md).

## Typical access problems
- Employee sees only Dashboard, Checklist, Delegation: expected baseline; Assign Task / Unique Task / Approval Pending need grants.
- Admin sees only own tasks: lacks the Checklist permission in that company.
- No "Not Done" / "Transfer" / approve buttons: user is not ADMIN/SUPERADMIN.
- A recurring task does not appear on a day: holiday/weekend-off/leave rule applied (SKIP/SHIFT).
- Doer's task did not move during leave: tasks never move by themselves; the approver must transfer them in the leave review (HR FMS > Ticket) or on Task Delegation. The Backup Assignee is only the suggested default.
- Employee cannot transfer a task: Transfer is admin-only; one-time tasks cannot be transferred at all (extend the date instead).
- Checklist "Not Done" does not come back: it is saved as SKIPPED. Only an admin rejection on Approval Pending sends a completed task back to the doer.
