# Order 2 Dispatch (key `order_to_dispatch`) and Lead To Order (key `lead_to_order`)
Sources: Guider knowledge_base/order-to-dispatch/*.md, lead-to-order/*.md; backend prisma/schema.prisma, src/routes/orderToDispatch, src/services/orderToDispatch (StageItemService, CheckPOService, DispatchPlanService, TestReportService, MaterialReturnService, O2DSidebarCountsService), src/utils/o2dStageUtils.ts, src/services/leadToOrder, repositories/leadToOrder (CallLogRepository, EnquiryRepository), O2DWorkflowConfigRepository.ts, systemAccess.service.ts; frontend sidebar_const.tsx, systemSectionMapping.ts, features/order2dispatch, features/leadToOrder.

## Order 2 Dispatch: where to click
Top menu 'Systems' > 'Order 2 Dispatch' > item (label = path, Section key):
Dashboard (/order2dispatch/dashboard, dashboard); Order (/order2dispatch/order, order); Check for Delivery (/order2dispatch/check-delivery, check_delivery); Dispatch Planning (/order2dispatch/dispatch-planning, dispatch_planning); Account Approval (/order2dispatch/account-approval, account_approval); Logistic (/order2dispatch/logistic, logistic); Test Report (/order2dispatch/test-report, test_report); Invoice (/order2dispatch/invoice, invoice); Confirm Receipt (/order2dispatch/confirm-receipt, confirm_receipt); Material Return (/order2dispatch/material-return, material_return); Management Approval (/order2dispatch/department-approval, section key department_approval); Credit Note (/order2dispatch/credit-note, credit_note); Return of Material (/order2dispatch/return-of-material, return_of_material).
Check PO (/order2dispatch/check-po), Weightment Entry (/order2dispatch/weightment-entry) and Material Receipt (/order2dispatch/material-receipt) exist as pages in the frontend but are NOT sidebar items. Their live Section keys are not verified.
Every stage screen has Pending and History tabs.

## Flow
The main path is quantity-based per item: every stage tracks processed / cancelled / rejected quantity of each order item, and only the processed quantity moves on to the next stage, so one order can be split over several plans and dispatches (statuses PARTIAL / COMPLETED per item). Stage order in code: Check for Delivery > Dispatch Planning > Account Approval > Logistic > Test Report > Invoice > Confirm Receipt. A stage decision can be edited or reverted from History only by a SUPERADMIN and only while the next stage has not acted on it.
1. Order: Add New Order (PO Number required, PO date and value, Customer, Sales Person, Payment Term, requested delivery date, Transport Type FOR / Ex Factory / Ex Factory But paid by Us; items are finished-goods products with quantity and price). Saving the order immediately puts every item into Check for Delivery. Orders can come from Lead To Order (tagged "Lead Order", source LEAD_TO_ORDER).
2. Check for Delivery: per item set stock availability: In Stock, For Production Planning (redirects to Production Planning orders), or From Purchase (opens a Purchase Indent popup). Availability values in schema: IN_STOCK, PRODUCTION_PLANNING, PURCHASE, PARTIAL, OUT_OF_STOCK. Whatever the choice, once availability is set the order appears in Dispatch Planning (it is not a branch that stops).
3. Dispatch Planning: set committed final delivery date and dispatch quantity per item (capped at the quantity not yet planned; several plans per order are possible). The plan goes to Account Approval as PENDING.
4. Account Approval: Approve or Reject the dispatch plan (accountApprovalStatus PENDING / APPROVED / REJECTED). Only approved plans go to Logistic. A REJECTED plan no longer counts as planned quantity, so that quantity shows again in Dispatch Planning to be planned anew (a decision can also be edited/reverted from History).
5. Logistic: pick items, Transporter (vendor of type Transport), truck no, driver, bilty no and image, type of rate (Fix Amount, Per Metric Ton, Ex Factory Transporter). Creates the Dispatch record.
6. Test Report: per item Approved or Rejected, optional report file. Extra fields appear if configured (see below). A rejected item is only recorded as rejected quantity (it is not processed on to Invoice) and nothing goes back to Logistic; any submitted test report, approved or rejected, makes the dispatch available on Invoice.
7. Invoice: items, rate, invoice number (default INV-<PO number>), date, vehicle, bilty, bill amount; weighment number and slip are stored on the invoice.
8. Confirm Receipt: receipt date, remarks, optional proof image (dispatches that have an invoice and no receipt yet).
9. Material Return (return branch): created from an invoice (look up by invoice/bill number or bilty number); the code does not require Confirm Receipt first. Choose item, return qty, reason (Damage, Quality Issue, Wrong Material, Short Life, Other), debit note file, reason image, transport type. A Return No. is generated; status PENDING_DEPARTMENT_APPROVAL.
10. Management Approval: Approve (transport type required) or Reject the return (labels Pending Management Approval, Management Approved, Management Rejected). Status DEPARTMENT_APPROVED or DEPARTMENT_REJECTED. A rejected return stops there: it never reaches Credit Note.
11. Credit Note: Credit Note Date, No., and Copy (all required) for approved returns (status CREDIT_NOTE_CREATED).
12. Return of Material: transporter name and mobile, vehicle no, received delivery date (all required); status becomes MATERIAL_RETURNED.
Check PO (hidden page, per-item approved quantity + remarks): Reject sets the order to CANCELLED; Approve sets CONFIRMED (all items) or PARTIAL. In the code it is not a gate in front of Check for Delivery (stage items are created when the order is saved), so it is left out of the process chart.
Dashboard: 12-stage pipeline, bottlenecks, top customers and products.

## O2DWorkflowConfig
One row per company (table o2d_workflow_config) holding `testReportFields`: a list of extra fields {key, label, isRequired, isEnabled} shown in Test Report and Invoice dialogs when enabled. Edit: Order 2 Dispatch > Test Report > 'Configure Test Fields' button (shown only to ADMIN or SUPERADMIN role). API /order-to-dispatch/workflow-config/test-report-fields. It configures nothing else.

## Setup needed first (O2D)
- Customers and transporters as Vendors (Settings > Masters > Vendors; vendor types PURCHASE, SALES, STORE, SERVICE, TRANSPORT, OTHER).
- Finished-goods Products with UOM and base price (Settings > Masters > Products); Payment Terms (Settings > Masters > Payment Terms).
- Optionally Test Report fields; approvers in Permissions.

## O2D typical access problems
- Stage not visible: Section not granted (Management Approval uses key department_approval).
- Customer missing in the Order form: add a vendor, or use the + next to Customer.
- "Configure Test Fields" missing: user role is not ADMIN/SUPERADMIN.

---
# Lead To Order (key `lead_to_order`)
## Where to click
'Systems' > 'Lead To Order' > Dashboard (/lead-to-order/dashboard, dashboard); Leads (/lead-to-order/leads, leads); Call Tracker (/lead-to-order/call-tracker, call_tracker); Pending Quotation (/lead-to-order/pending-quotation, pending_quotation); Quotation (/lead-to-order/quotation, quotation); Enquiry Tracking (/lead-to-order/enquiry-tracking, enquiry_tracking); Order Received (/lead-to-order/order-received); Order Not Received (/lead-to-order/order-not-received). The last two have no Section key in systemSectionMapping.ts (how they are gated is not verified in code).

## Flow
1. Leads: New Lead form. Auto lead number (LD-001...). Required: Lead Source, SC Name (a system user handling the lead), Company Name. Sales Person comes from SALES-type vendor contacts. Up to 3 contact persons, product requirements, notes. Lead Source/Type are created inline with Add.
2. Call Tracker: Pending and History tabs (Pending = lead status NEW or CONTACTED). 'Call Now' opens Log Call: Status is Enquiry Received (YES), Expected (needs Next Action and Next Call Date) or Not Interested; Customer Says is required. Expected keeps the lead pending for the next call. Enquiry Received marks the lead QUALIFIED and creates the Enquiry (Approach Incoming/Outgoing) in stage MAKE_QUOTATION; this is the only way an enquiry is created in the screens. Not Interested marks the lead CANCELLED. A QUALIFIED or CANCELLED lead is frozen: "This lead has already been closed and cannot be updated".
3. Pending Quotation: enquiries still open (status PENDING) that have no quotation made yet, whatever their stage. 'Make Quotation' opens Quotation with lead and enquiry linked; making the quotation clears it from this list.
4. Quotation: tabs Generator, Revise, History. Needs Lead, our bank details, items (product, quantity, rate, discount, GST %), terms. Revisions are numbered like QT-001-01. Quotation status CREATED, SENT, REVISED. The first time a quotation is sent while the enquiry is still at MAKE_QUOTATION, the enquiry moves by itself to Order Expected; after that quotation actions never change the stage.
5. Enquiry Tracking: Pending and History. Process dialog, Current Stage: Order Expected, Negotiation (both need next call date), Order Received, Order Not Received (reason required), On Hold. Enquiry stages in schema: MAKE_QUOTATION, ORDER_EXPECTED, NEGOTIATION, ON_HOLD, ORDER_STATUS. Order Expected, Negotiation and On Hold keep the enquiry in Pending. Order Received / Order Not Received move it to History (ORDER_STATUS with YES / NO); creating, revising or sending a quotation on a closed enquiry puts it back to Pending.
6. Order Received: needs PO Number; final order items (PO qty, rate); transport type. It automatically creates an Order in Order 2 Dispatch (source LEAD_TO_ORDER, number DO-<FY>-###). If that order cannot be created (for example the PO number already exists) the enquiry is still saved as Order Received and a message tells you to fix the PO number. Order Not Received closes the enquiry with no order. The Order Received and Order Not Received pages list the History enquiries with result YES / NO.
Delay/TAT badges compare actual with planned time (Settings > TAT Manager).

## Setup needed first (L2O)
Vendors incl. a SALES type for sales persons and companies, Products, users (as SC Name), your company profile (logo, GSTIN, bank details appear on quotations).

## Typical access problems (L2O)
- Quotation opens without a lead: pick the lead manually.
