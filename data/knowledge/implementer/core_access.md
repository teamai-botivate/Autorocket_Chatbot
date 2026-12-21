# Access model: who can see and do what

Sources: backend_botivate_os src/features/permissions (permissions.service.ts, systemAccess.service.ts, profileSidebarMenu.service.ts), prisma/schema.prisma (UserPermission, ProfileSidebarMenu, DepartmentSystem, UserDepartment, Designation), frontend_botivate_os src/utils/sidebarFilter.ts, src/features/settings, src/features/profile.

## The layers (a page shows only if every layer allows it)
1. Role. SUPERADMIN has every system.
2. Profile sidebar menus (ProfileSidebarMenu: userId + menuKey + canAccess). Menu keys: dashboard, ai-boardroom, ai-boardroom-<agent>, training, owner-dashboard, executive-assistance, pc, master (Master/Settings), directory, and Profile pages my-profile, create-user, security, notifications, users (Manage Users), permissions, system (System Settings), billing, subscription, company-profile, sessions, release-notes. A user without the row (or canAccess=false) does not see that menu. Where to click: Profile > Permissions (pick the user) or Profile > Create User when creating.
3. Section permissions (UserPermission per user per Section): canRead, canWrite, canApprove, canDelete, canSee. canSee is derived from canRead; the sidebar shows a page when the section is active and canRead or canSee is true. A system appears only if the system is active and the user can read/see at least one active section of it. Where to click: Profile > Permissions (per user, per system and section; there is also an "All Systems" dialog to grant a whole module at once).
4. Department Wise System (DepartmentSystem: department + systemKey). If the company has mapped systems to departments, the sidebar is also narrowed by the user's department: a department mapping only narrows, it never grants. If no department mapping exists, nothing is narrowed. Where to click: Settings > Access > Department Wise System.
5. Backend check: API routes of a single system require the user to hold canRead or canSee on at least one active section of that system (SUPERADMIN exempt). Some shared routes (department list, notifications, own checklist tasks) are open to every signed-in user.

## What each permission flag means
- canRead / canSee: can open the section's page and see data.
- canWrite: can create/edit records in the section.
- canApprove: marks the user as an approver for the section. In several systems (Purchase, Store FMS, Payment Workflow, Order 2 Dispatch) the approval step is gated by the system-level check and the screen, not per step (not verified in code for every page); per-section read/write/approve/delete checks are enforced in Checklist and Doc Submanager routes.
- canDelete: may delete records in the section.
- assignedUserId ("Assigned To"): the user nominated as the owner/responsible person of that section for this user's row.
- includedInMIS: the section's work is counted in MIS performance; it is only kept when canRead is true.
- isPcIncharge: "PC Incharge" for the section; only settable on sections Process Control tracks. Stored; currently read by the Systems & Stages view (see wf_process_control).

## Always-on baseline
Every employee can work their own Checklist & Delegation tasks (dashboard, checklist, delegation) whatever the Permissions page says. The Dashboard menu is a baseline page for every user.

## Departments, user departments, designations
- Department (Settings > Masters > Departments): name, optional code, status ACTIVE/INACTIVE. A user has one primary department (User.departmentId, chosen in Create User) and may belong to more via UserDepartment (Settings > Access > User Departments; one row can be marked primary).
- Designation (Settings > Access > Designations): a hierarchy (each designation may have a parent). A user's designation is a text field in Create User (User.designation).
- Reporting person / HOD name and backup assignee are text/ID fields on the user (Create User).

## Tally access
Tally is a separate top-level menu with its own pages as sections of system tally. Which Tally companies a user may open is stored in TallyUserCompanyAccess (Tally > Setup > Users & Access). A user with no Tally page cannot use the AI Accountant.

## Typical "why can't X see Y" checklist
1. Is the user active (User.isActive) and not deleted?
2. Does the user have the menu (ProfileSidebarMenu canAccess) for that top-level item?
3. Does the user have canRead/canSee on at least one active section of the system, and on the specific section?
4. If Department Wise System is configured: is the system mapped to the user's department(s)?
5. Is the system/section itself active (System.isActive, Section.isActive)?
6. For AI Boardroom agents: see core_boardroom_agents.
