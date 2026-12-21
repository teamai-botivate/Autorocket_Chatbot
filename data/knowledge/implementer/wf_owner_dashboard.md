# Owner Dashboard, Today Reports and Systems & Stages
Sources: frontend_botivate_os/src/app/(dashboard)/(os_filed)/owner-dashboard/{page.tsx, today-reports/page.tsx, systems-stages/page.tsx}, src/features/owner-dashboard/components/TallyBooksCard.tsx, src/const/sidebar_const.tsx; backend_botivate_os/src/services/OwnerDashboardService.ts, src/controllers/OwnerDashboardController.ts, src/routes/ownerDashboard.routes.ts (GET /api/owner-dashboard).

## What it is
The sidebar menu **"Owner Dashboard & Today Reports"** has three pages: **Owner Dashboard** (/owner-dashboard), **Today Reports** (/owner-dashboard/today-reports) and **Systems & Stages** (/owner-dashboard/systems-stages) (the menu also holds the SCOT Report group). The Owner Dashboard is a READ-ONLY, live business overview for the owner: it does not hold data of its own and nothing is entered here. It pulls the numbers of the other Autorocket systems (Financial System, Order 2 Dispatch, HR FMS, Purchase, Store FMS, Complaint Tracker, Repair System, Payment Workflow, Petty Cash, Checklist) into one page, with a link from each block to that system's own dashboard.

Where to click: sidebar > Owner Dashboard & Today Reports > Owner Dashboard.

There is no "Reports", "Data Analysis" or "Decision Tools" page under the Owner Dashboard. To act on a number, click the link of that block (it opens the system's own dashboard) or a Quick Action.

## Owner Dashboard (what you see, top to bottom)
Header: "Owner Dashboard", today's date, the financial year (FY) and a "Live Data" badge. If the data cannot be loaded a red banner says "Failed to load dashboard data".

1. **Eight number cards:** Total Budget (with the FY), Budget Used (% and amount of the allocated budget; red above 80%), Total Orders (pending and dispatched), Active Employees (total and left), Purchase Pending (pending approvals and total indents), Open Complaints (resolved and resolution rate), Petty Cash Balance (approvals pending), Payment Pending (count, amount, paid this month).
2. **Books (Tally) card:** Net sales, To collect, To pay, Cash & bank, Net profit, Stock value, the top Tally alerts, how fresh the Tally data is (older than 24 hours is shown as stale), a company picker (the choice is remembered in the browser) and a button into Tally. It reuses the Tally Overview and Alerts, so the user's Tally page permissions decide what shows: no Tally access means no card; no Profit & Loss page means no profit figure.
3. **Budget Utilization by Module** (bar chart: allocated vs used, in rupees, for the current FY) and **Complaint Status** (pie: Resolved, Pending, In Progress).
4. **Repair Work Orders** (Total Jobs, Pending, Completed, Overdue; link to the Repair System dashboard), **Store FMS Overview** (Total Indents, Low Stock, Out of Stock, Total POs Raised, Pending Indents; link to the Store FMS dashboard), **Finance Overview** (Allocated, Used, Remaining, Payment Approvals Pending, Petty Cash Balance, Paid This Month; link to the Financial System dashboard), **Employee Overview** (Total, Active, Left / Notice; link to the HR dashboard).
5. **All Systems Overview:** one tile per system with one headline number and a link to its dashboard: Financial System, Order 2 Dispatch, HR FMS, Purchase, Store FMS, Complaint Tracker, Repair System, Payment Workflow, Petty Cash, Checklist & Delegation, MaintenancePro, MIS, Production Planning, Lead To Order, Training, Doc Submanager, Asset Management, AI Boardroom.
6. **Recent Activities:** the latest orders, complaints and purchase entries, each with its module and a link.
7. **Live Alerts:** computed by fixed rules, never by AI: items out of stock (high), repair jobs overdue (high), items on low stock (medium), payment approvals pending (medium), purchase indents pending (low). You can dismiss an alert for this visit and use "Restore N dismissed" to bring them back. With nothing wrong the list is empty.
8. **Quick Actions:** Add Order, Generate Invoice, Start Production, New Purchase, Record Payment, New Repair Job, View Financial, Schedule MOM (each opens that system's page).

The data is cached in the browser for about two minutes; reload the page to refresh sooner.

## Which company's numbers
The page shows the numbers of the company the user is working in. An organisation owner who switched to "All Companies" sees all the organisation's companies added together (the server resolves the tenant scope). Each block is read separately: if one system fails to answer, only its numbers stay at 0 or "—"; the rest of the page still loads.

## Today Reports (/owner-dashboard/today-reports)
A day-wise operational report, with a "Live Data" badge and a button back to the Owner Dashboard. **Date filter:** Today, Yesterday, a Custom Date picker, and previous-day / next-day arrows (the next-day arrow stops at today). Sections, each with a "View ..." link into the system: Today's Orders (buttons New Order, Dispatch Planning, Check Delivery), Today's Production, Today's Finance Report, Today's Attendance, Today's Alerts, Quick Actions, All Module Dashboards, Purchase & Store, HR & Compliance, Maintenance & Complaints, Sales & Business Pipeline.

## Systems & Stages (/owner-dashboard/systems-stages)
Titled "Systems & Stages: clear ownership and live health of every stage". It is the read-only map of who is responsible for each stage of each system and how healthy the stage is; it is the same section Process Control uses (see the Process Control file: PC Incharge, Responsible, Executive). To change who is responsible, use the Permissions page (Write access and the "PC Incharge" column), not this page.

## Who can open it, and how to give access
- It is a sidebar menu: a user sees "Owner Dashboard & Today Reports" only when that menu is allowed for them (Permissions page > sidebar menus; also on Create User). Systems & Stages is under the same menu.
- Each block still reads its own system's data. A user with the menu but without a system gets 0 or "—" in that block, and the Books (Tally) card is hidden without Tally access.
- Nobody edits anything on these pages; Quick Actions and the block links open pages that apply their own permissions.

## Good to know / common problems
- **A card shows 0 or "—":** that system has no data yet for this company, or it did not answer. Open the system's own dashboard from the block link.
- **"Total Budget: No active budget":** no budget is set for the current financial year in the Financial System.
- **No Books (Tally) card:** the user has no Tally page access, or Tally is not connected for this company.
- **Numbers differ from a system's own dashboard:** the Owner Dashboard is a summary (cached about two minutes); the system dashboard is the detailed source.
- **An owner sees only one company:** choose "All Companies" in the organisation switcher to see the combined view (only for the organisation owner).
- Not in these pages (do not promise them): exporting the Owner Dashboard, setting alert rules, editing numbers, saving a custom layout.
