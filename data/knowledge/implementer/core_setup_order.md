# Setting up Autorocket for a new company: recommended order

Sources: frontend_botivate_os src/features/settings (main_settings.tsx groups), src/features/profile (createUser, permissions, companyProfile), src/const/sidebar_const.tsx, backend_botivate_os docs and the module files in this knowledge base. The order is a recommendation derived from what depends on what; it is not enforced by the software.

1. Company Profile and AI key. Where: Profile > Company Profile (name, factory address, state, business type, GSTIN, PAN, pin code, phone, email) and, on the same page, the AI API Key (OpenAI or Claude). Without the key the AI Boardroom cannot answer.
2. Working calendar. Where: Settings > Operations > Holidays, Company Shift; working days (Settings, working-days page). Needed by Checklist & Delegation, HR attendance and TAT. TAT rules: Settings > Operations > TAT Manager.
3. Departments. Where: Settings > Masters > Departments.
4. Designations. Where: Settings > Access > Designations (optional hierarchy).
5. Users. Where: Profile > Create User (full name, 10-digit phone, optional email, employee ID, department, shift, weekend off, backup assignee, reporting person, HOD, designation, role). A temporary password is shown once after creation. Users are managed in Profile > Manage Users. Extra department membership: Settings > Access > User Departments.
6. Menus and permissions per user. Where: Profile > Permissions (or on Create User). Grant sidebar menus first, then per system/section Read/Write/Approve/Delete; set Assigned To, MIS inclusion and PC Incharge where needed.
7. Department Wise System (optional but recommended in bigger companies). Where: Settings > Access > Department Wise System: tick the systems each department should see.
8. AI Boardroom agents by department. Where: Settings > Access > Department Wise AI Agents; manual extras in Profile > Permissions.
9. Master data per module before first use (details are in each workflow topic):
   - Products, UOM, Vendors, Payment Terms, BOM, Head Master (expense categories, branches, vendors), Technicians, Bank & Loans, Fixed Assets: Settings > Masters / Operations / Fixed Assets.
   - Machines: Settings > Operations > Machines (used by MaintenancePro).
   - Doc Submanager > Master Data; Inventory System masters; HR employees (Employee List).
10. Escalation and follow-up. Where: Settings > Access > Management Follow-Up (overdue escalation chain); PC incharges in Profile > Permissions.
11. Integrations. WhatsApp (WhatsApp > Accounts), Tally (Tally > Setup > Tally Sync, Users & Access, Setup Guide), Settings > Access > Integrations and Embedded Systems.
12. Test with one real user per role: log in as that user and check the sidebar against the intended access.

## Tips
- Create departments before users so each user can be given one.
- Grant a user the menu AND the section permission; one without the other shows nothing.
- Review who has no permission: Profile > Permissions lists users with their grants; the AI Implementer can also list users with no permission on a system.
