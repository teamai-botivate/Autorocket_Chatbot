# Store FMS (key `store_fms`) and Inventory System (key `inventory_system`)
Sources: Guider knowledge_base/purchase-sfms-indent/store-fms-*.md; backend indent.md (design doc), prisma/schema.prisma (SFMS*, Inventory*), src/routes/sfms, src/routes/inventory/index.ts, SFMSPaymentService.ts, systemAccess.service.ts; frontend sidebar_const.tsx, systemSectionMapping.ts, main_settings.tsx.

## Store FMS: where to click
Top menu 'Systems' > 'Store FMS' > item (label = path, Section key):
- Dashboard = /store-fms/dashboard (dashboard); Quotation = /store-fms/quotation (quotation)
- Store Issue = /store-fms/store-issue (store_issue); Issue Data = /store-fms/issue-data (issue_data); Inventory = /store-fms/inventory (inventory)
- Create Indent = /store-fms/create-indent (create_indent)
- Department Indent Approval = /store-fms/department-indent-approval (department_indent_approval)
- Vendor Update = /store-fms/vendor-update (vendor_update)
- Department Approval = /store-fms/department-approval (department_approval)
- Management Approval = /store-fms/management-approval (management_approval)
- Pending PO to be Created = /store-fms/pending-po-created (pending_pos); Create PO = /store-fms/create-po (create_po); PO History = /store-fms/po-history (po_history)
- Store In = /store-fms/store-check (store_in); HOD Check = /store-fms/hod-check (hod_check)
- Reject For GRN = /store-fms/reject-grn (reject_grn); Send Debit Note = /store-fms/send-debit-note (send_debit_note); Bill Not Received = /store-fms/bill-not-received (bill_not_received); Audit Data = /store-fms/audit-data (audit_data)
Not in the Store FMS menu any more (checked in sidebar_const.tsx): Lifting (/store-fms/lifting) is commented out of the sidebar; Freight Payment and Make Payment now live under 'Payment Workflow' (Freight Payment = /payment-workflow/freight-payment, Vendor Payment = /payment-workflow/vendor-payment, Make Payment = /payment-workflow/make-payment) and the old /store-fms/freight-payment and /store-fms/make-payment links only redirect there. A Store Out Approval page (/store-fms/store-out-approval) and a Three Party rate page (/store-fms/rate-approval) exist as routes but are not in the menu.

## Flow (matches the manager's process-flow chart, checked against the code)
1. Create Indent: requester raises a store indent (indent number, indenter name, product, quantity, UOM, specifications, area of use, group head, department). Starts as status DRAFT.
2. Department Indent Approval: the department decides, per quantity, REGULAR, THREE_PARTY or REJECTED (SFMSApprovalStatus; API PATCH /sfms/indents/:id/approve). Fully approved = DEPT_APPROVED (partly = PARTIALLY_APPROVED / PARTIALLY_REJECTED). A rejected indent ends as REJECTED_BY_DEPT; it does not move on, so the requester raises a new indent (chart: 'No - dobara' back to Create Indent).
3. Quotation (Three Party only): for a THREE_PARTY decision the Quotation page gets a quotation + email for every tagged Store vendor (auto-quotation job); a REGULAR indent never uses Quotation. Quotation stores quotation no., values with and without tax, file, bank details.
4. Vendor Update: purchase records the vendor and rate (REGULAR: one vendor and rate; THREE_PARTY: the candidate vendors with rates). REGULAR moves the indent to RATE_FINALIZED right away.
5. Department Approval: department re-approves the rate / vendor (dept-reapprove API). For THREE_PARTY the final vendor is picked on this page too (rate-approvals API) and then the indent is RATE_FINALIZED. If the department rejects the rate the indent becomes REJECTED_BY_DEPT and the process stops there: it does NOT go back to Vendor Update. Approved = DEPT_REAPPROVED.
6. Management Approval: final approval (mgmt-approve API): MGMT_APPROVED goes on, REJECTED_BY_MGMT stops (not on the manager's chart; from code).
7. Make PO = Pending PO to be Created, Create PO and PO History (the pending list takes MGMT_APPROVED indents).
8. Store In (Purchase): the store confirms the received quantity. Nothing waits for Lifting: Lifting is a dead end (a lift record does not gate Store In or HOD Check). Stock is posted to inventory at Store In (status STORE_CHECKED_IN).
9. HOD Check: HOD checks quantity and quality (rejected qty, remarks; serials per approved piece); the checker is recorded for MIS credit.
10. Qty / Quality OK? Yes (no mismatch): an 'Approved' GRN row and an Audit Data entry are created automatically, the indent becomes INVENTORY_POSTED, and the item is eligible for Store Out Request; the approved quantity goes to Inventory and Audit. A partial rejection (rejected qty > 0) removes only that quantity from stock.
11. Store Out Request / Store Out Return: issue and return of the stocked material (Store Issue and Issue Data pages, see below).
12. No / Mismatch: the HOD rejects (or the approved qty works out to 0), stock is reversed and the GRN row is HOD_REJECTED. Reject For GRN lists it (reason) and makes it GRN_REJECTED.
13. Send Debit Note: debit note number, copy, bill copy, goods return copy, purchaser status; the indent becomes DEBIT_NOTE_ISSUED and a Payment Workflow entry (source SFMS_DEBIT_NOTE) is synced. After the debit note the accepted quantity goes to Inventory and Audit.
Audit Data: five sub-stages (Audit Data, Rectify Mistake, Reaudit Data, Tally Entry, Again Audit), updated through /sfms/audit/:id/stage; finishing sets the indent to AUDIT_COMPLETE.
Side pages after an approved HOD Check (not on the manager's chart): Bill Not Received tracks arrived material with no vendor bill (bill status Received / Not Received / Partial, vehicle, driver). Freight and vendor payments are requested from Payment Workflow (source modules SFMS_PO, SFMS_FREIGHT, SFMS_DEBIT_NOTE) and approved and paid there (see wf_finance_tally_mis.md).
The recommended status list in the design doc indent.md differs partly from the real SFMSIndent.status strings; the ones the services write are DRAFT, DEPT_APPROVED, RATE_FINALIZED, DEPT_REAPPROVED, MGMT_APPROVED, LIFTING_IN_PROGRESS, STORE_CHECKED_IN, INVENTORY_POSTED, GRN_REJECTED, DEBIT_NOTE_ISSUED, AUDIT_COMPLETE, REJECTED_BY_DEPT, REJECTED_BY_MGMT.

## Store Issue and Inventory (Store FMS)
- Store Issue: one page for issuing and returning. Issuing a quantity (to a person / department, serials if the product has them) deducts stock immediately; there is no approval step in code. Returning (returned by, returned qty, reason) adds the quantity back. Issue Data shows the Pending (issued), Return and History tabs. (A separate Store Out Approval page for indents of type 'Store Out' exists but is not in the menu.)
- Inventory: current stock per product with Indented / Approved / Store In history. Stock is kept in Product.quantity, shared with the Inventory System and Production Planning.

## Setup needed first
- Products with unit (Settings > Masters > Products, UOM), Vendors (Settings > Masters > Vendors), Departments (Settings > Masters > Departments; department master is readable by Store FMS per CROSS_SYSTEM_RULES).
- Permissions: give each person the Sections for their stage (approvers get the approval Sections, store people Store In / Store Issue, HOD gets HOD Check, accounts gets Audit Data (payments are under Payment Workflow)).

## Who approves
Approver identity is per Section grant (Department Indent Approval, Department Approval, Management Approval, HOD Check). API access is gated at system level (prefix `sfms` -> `store_fms`). canApprove / assignedUser enforcement per Store FMS step is (not verified in code).

## Typical access problems
- Menu items missing: Section not granted (Permissions screen); whole system missing: no active section in `store_fms`.
- Payment stuck after a freight / vendor payment request: waiting in Payment Workflow approval.

---
# Inventory System (key `inventory_system`)
Where to click: 'Systems' > 'Inventory System' > Dashboard (/inventory-system/dashboard, dashboard), Raw Material Data (/inventory-system/raw-materials, raw_materials), Finished Good Data (/inventory-system/finished-goods, finished_goods), Semi Finished Good Data (/inventory-system/semi-finished-goods, semi_finished_goods), Packaging Data (/inventory-system/packaging, packaging), Coupon Data (/inventory-system/coupons, coupons), Stock Adjustment (/inventory-system/stock-adjustment, stock_adjustment).
- Masters: product categories are Product.itemType values RAW-MATERIAL, FG, SEMI-FINISHED GOOD, PACKAGING. Products are created in Settings > Masters > Products.
- Stock Adjustment page (API /inventory): Stock Adjustments (FACTORY_IN +, FACTORY_OUT -, with reason; raw material or finished good), OP. Stock tab (opening stock with as-of date), Physical Stock tab (physical count; variance versus system quantity is posted to the ledger immediately).
- Raw Materials "New Transaction": manual stock IN or OUT with auto number TXN-nnnnnn, adjusts Product.quantity.
- Stock history merges manual transactions, Store FMS and Production Planning movements per product; reports cover purchase flow summary, production consumption/output, sales flow, and a Daily Consumption report. "Recalculate and Verify" previews and corrects stock that disagrees with the ledger.
- Re-Order Alert (Dashboard): choose responsible user(s) per category; a daily WhatsApp PDF lists products at or below reorder quantity (reorderQty); "Send Now" sends a manual test. WhatsApp need: not verified.
