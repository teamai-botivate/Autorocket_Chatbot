# Autorocket overview: roles, menus and systems

Sources: backend_botivate_os prisma/schema.prisma (Role, User, Tenant, System, Section), frontend_botivate_os src/const/sidebar_const.tsx, src/const/systemsList.ts, src/features/profile/shared/types/types.ts.

## Roles (User.role)
- SUPERADMIN: full access to everything in the company, including every Profile page. SUPERADMIN is never listed on the Permissions page (his access is not editable there) and always sees every AI Boardroom agent.
- ADMIN: manages users, settings and permissions as far as the SUPERADMIN has granted menu access; with no explicit AI Boardroom rows an ADMIN keeps all agents.
- USER: an employee. Sees only what the administrator grants (menus + section permissions). Everyone can work their own Checklist/Delegation tasks.
- COMPANY: a tenant-level account type used in company/onboarding flows (the Create User form lists it as a role option).
- Login is by mobile number and password (the Create User form asks for a 10-digit phone; the temporary password is shown once after creation).

## Main sidebar (labels as in the app)
Dashboard; AI Boardroom (with the AI agents); Owner Dashboard & Today Reports (Owner Dashboard, Today Reports, Systems & Stages); Executive Assistance; PC (Process Control); Management Follow-Up; Systems (all business systems below); Directory; Training; Certificates; WhatsApp; Tally. Profile pages (Profile menu): My Profile, Company Profile, Create User, Manage Users, Permissions, System Settings, Security, Notifications, Login Sessions, Account Billing, Platform subscription, What's New. Settings (top menu "Master (Settings)") has groups Operations, Masters, Fixed Assets, Access.

## Business systems (menu Systems > label; key used in permissions and Department Wise System)
Checklist & Delegation (checklist_delegation), MaintenancePro (maintenance_pro), MIS (mis), Inventory System (inventory_system), Lead To Order (lead_to_order), Order 2 Dispatch (order_to_dispatch), HR FMS (hr_fms), Complaint Tracker (complaint_tracker), Purchase (purchase), Doc Submanager (doc_submanager), Store FMS (store_fms), Production Planning (production_planning), Financial System (financial_system), Payment Workflow (payment_workflow), Asset Management (asset_management), MOM System (mom_system), Petty Cash (petty_cash), Work Order (work_order), Workflow Builder (workflow_builder), WhatsApp (whatsapp). Tally has key tally. Settings has key settings_master.
Each System has Sections (one per menu page, e.g. Purchase > Indent). Per-section permissions are what decide which pages appear.

## Multi-tenant facts
- Every record belongs to one company (tenantId). Users, departments, systems, sections and permissions are per company.
- An organisation can own several companies; "All Companies" merges views for the organisation owner (the AI Boardroom answers per company in that mode).
- The company's AI key (OpenAI or Claude) is stored once per company; the AI Boardroom needs it (see setup order).
