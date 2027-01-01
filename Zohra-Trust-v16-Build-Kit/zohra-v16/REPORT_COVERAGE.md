# Report separation (Phases 3B and 3B.1)

Code: `zohra_trust/utils/reports.py`. Tests: `zohra_trust/tests/test_company_reports.py` (ordinary user and Administrator, units A, B, C and A again, over HTTP, with fictional data).

## Rule

While a company is selected, a report runs only if it is on the list below. 45 of the 204 installed reports are on it. Every other Query or Script Report is refused. Report Builder reports run through the list views, where the existing company conditions apply.

Without a selection (jobs, console) ERPNext behaviour applies. Emailed reports are the exception: see below.

## What the server does for every allowed report

| Question | Behaviour |
|---|---|
| Server path | `frappe.desk.query_report.run`, `export_query`, `make_prepared_report`, checked in `auth_hooks` before they run |
| Company omitted | The selected company is filled in |
| Other company, group company, or several companies | Refused |
| Account, warehouse, cost center or price list of another company | Refused |
| Report name of a saved custom report | Checked as the report it is built on |
| Auto Email Report | Saved filters must name one unit that the report's user may work in, and the report must be on this list. Checked on save, enable, send, download and scheduled run. Listed, opened, changed and deleted only in that company. The scheduler runs it as that user inside that company; a refusal is logged and nothing is sent |
| Prepared report | Listed, opened, downloaded and reused only in the company it was run for; its private file too |
| Export to CSV or Excel | Same check as running it; CSV and real .xlsx files checked over HTTP. Native export permission still applies |
| Export in background | Refused: Frappe attaches the file to the Report, where nothing records its company |
| Saved custom report | Frappe runs its stored filters instead of the request's on first load. The stored filters must name the selected company and no other unit's records, so a view works only in the company it was saved for |
| Print and PDF | Built by the browser from the rows on screen; real PDFs of two units checked |
| Caching | The server keeps no result cache apart from prepared reports. A company switch reloads the page |
| Native permissions | Unchanged. The check only refuses |
| Screen | The company filter shows the selected company and is read only |

## Allowed reports

| Report | Type | Module | Company filter on screen | Reads with | Prepared | Test evidence |
|---|---|---|---|---|---|---|
| Account Balance | Script Report | accounts | Link | get_all/get_list, shared helper | no | Rows checked for other units |
| Accounts Payable | Script Report | accounts | Link | shared helper | no | Rows checked for other units; outstanding equals the unpaid bill |
| Accounts Payable Summary | Script Report | accounts | Link | shared helper | no | Rows checked for other units |
| Accounts Receivable | Script Report | accounts | Link | query builder, SQL, get_all/get_list, shared helper | no | Rows checked for other units; own figures checked |
| Accounts Receivable Summary | Script Report | accounts | Link | query builder, get_all/get_list, shared helper | no | Rows checked for other units; own figures checked |
| Balance Sheet | Script Report | accounts | from included script | get_all/get_list, shared helper | no | Rows checked for other units; figures reconciled |
| Bank Clearance Summary | Script Report | accounts | none | query builder, shared helper | no | Rows checked for other units |
| Bank Reconciliation Statement | Script Report | accounts | Link | query builder, shared helper | no | Rows checked for other units |
| Batch-Wise Balance History | Script Report | stock | Link | query builder, get_all/get_list, shared helper | no | Rows checked for other units; own figures checked |
| Budget Variance Report | Script Report | accounts | Link | query builder, SQL, get_all/get_list, shared helper | no | Rows checked for other units; own figures checked |
| Cash Flow | Script Report | accounts | from included script | query builder, shared helper | no | Rows checked for other units; figures reconciled |
| Customer Ledger Summary | Script Report | accounts | Link | get_all/get_list, shared helper | no | Rows checked for other units; own figures checked |
| Financial Ratios | Script Report | accounts | Link | get_all/get_list, shared helper | no | Rows checked for other units |
| General Ledger | Script Report | accounts | Link | query builder, SQL, get_all/get_list, shared helper | no | Rows checked for other units; totals and closing balance equal GL Entry |
| General and Payment Ledger Comparison | Script Report | accounts | Link | get_all/get_list, shared helper | no | Rows checked for other units; own figures checked |
| Item Shortage Report | Script Report | stock | Link | query builder | no | Rows checked for other units; own figures checked |
| Item-wise Purchase Register | Script Report | accounts | Link | query builder, SQL, shared helper | no | Rows checked for other units; figures reconciled |
| Payment Period Based On Invoice Date | Script Report | accounts | Link | get_all/get_list, shared helper | no | Rows checked for other units |
| Procurement Tracker | Script Report | buying | Link | query builder, shared helper | no | Rows checked for other units |
| Profit and Loss Statement | Script Report | accounts | from included script | shared helper | no | Rows checked for other units; figures reconciled |
| Purchase Analytics | Script Report | buying | Link | shared helper | no | Rows checked for other units |
| Purchase Invoice Trends | Script Report | accounts | from included script | shared helper | no | Rows checked for other units |
| Purchase Order Analysis | Script Report | buying | Link | query builder, shared helper | no | Rows checked for other units |
| Purchase Order Trends | Script Report | buying | from included script | shared helper | no | Rows checked for other units |
| Purchase Receipt Trends | Script Report | stock | from included script | shared helper | no | Rows checked for other units |
| Purchase Register | Script Report | accounts | Link | query builder, SQL, shared helper | no | Rows checked for other units; grand total equals submitted invoices |
| Receipts and Payments Account | Script Report | trust_operations | Link | SQL, get_all/get_list | no | Rows checked for other units; figures reconciled |
| Received Items To Be Billed | Script Report | accounts | Link | shared helper | no | Rows checked for other units |
| Requested Items to Order and Receive | Script Report | buying | Link | query builder, shared helper | no | Rows checked for other units |
| Stock Ageing | Script Report | stock | Link | query builder, get_all/get_list | no | Rows checked for other units |
| Stock Analytics | Script Report | stock | Link | query builder, get_all/get_list, shared helper | no | Rows checked for other units |
| Stock Balance | Script Report | stock | Link | query builder, get_all/get_list, shared helper | yes | Rows checked for other units; quantity and value equal Bin |
| Stock Ledger | Script Report | stock | Link | query builder, get_all/get_list, shared helper | no | Rows checked for other units; figures reconciled |
| Stock Projected Qty | Script Report | stock | Link | query builder, shared helper | no | Rows checked for other units |
| Supplier Ledger Summary | Script Report | accounts | Link | shared helper | no | Rows checked for other units; figures reconciled |
| Supplier Quotation Comparison | Script Report | buying | Link | query builder, shared helper | no | Rows checked for other units |
| Total Stock Summary | Script Report | stock | Link | query builder, get_all/get_list | no | Rows checked for other units |
| Trial Balance | Script Report | accounts | Link | query builder, SQL, get_all/get_list, shared helper | no | Rows checked for other units; cash closing equals GL Entry |
| Trial Balance for Party | Script Report | accounts | Link | query builder, get_all/get_list, shared helper | no | Rows checked for other units |
| Warehouse Wise Stock Balance | Script Report | stock | Link | query builder, get_all/get_list | no | Rows checked for other units |
| Warehouse wise Item Balance Age and Value | Script Report | stock | Link | query builder, get_all/get_list, shared helper | no | Rows checked for other units |
| Day Book | Script Report | accounts | Link | query builder, match conditions | no | Rows checked for other units |
| Payment Ledger | Script Report | accounts | Link | query builder, match conditions | no | Rows checked for other units |
| Item-wise Purchase History | Script Report | buying | Link | query builder, match conditions | no | Rows checked for other units |
| Billed Items To Be Received | Script Report | accounts | Link | query builder | no | Rows checked for other units |

"Rows checked" means that no name, account or warehouse suffix, cheque number or telling amount of another unit appears in the result, chart or summary.

## Refused reports with a known reason

| Report | Why refused |
|---|---|
| Consolidated Financial Statement | Consolidated figures are not available yet. Run the statement in each company. |
| Item Prices | It mixes every company's purchase rates. Use the Item Price list. |
| Itemwise Recommended Reorder Level | It adds up every company's consumption. Use Stock Projected Qty. |
| Serial No Ledger | It has no company filter. Use Stock Ledger. |
| Item Wise Consumption | It has no company filter and adds up every company. Use Stock Ledger, or Out Qty in Stock Balance. |
| Stock Qty vs Batch Qty | It compares batches of every company. Use Batch-Wise Balance History. |
| Stock and Account Value Comparison | It needs perpetual inventory, which the trust keeps off. |

All other unlisted reports show: "It has not been checked for company separation."

## Operational shortlist

| Workflow | Allowed today |
|---|---|
| Accounts | Receipts and Payments Account, General Ledger, Trial Balance, Balance Sheet, Profit and Loss Statement, Cash Flow, Bank Reconciliation Statement, Budget Variance Report |
| Purchasing and suppliers | Purchase Register, Item-wise Purchase Register, Accounts Payable, Supplier Ledger Summary, Purchase Order Analysis, Requested Items to Order and Receive |
| Stock and hostel kitchen | Stock Balance, Stock Ledger, Stock Projected Qty, Stock Ageing, Item Shortage Report |

Still blocked and unchecked: Items To Be Requested and Batch Item Expiry Status (no company filter on screen).

## Not covered

- Dashboard charts and number cards that compute their own figures.
- Report Builder reports on screen were not tested one by one. Emailing a Report Builder report is refused.
- Food Expenditure Statement, Boarding Attendance, Result Sheet of Inmates and Report Pack are documents, not reports. Their company separation is the Phase 2 document rule.
- Drill-downs checked in the browser: Trial Balance, Balance Sheet and Profit and Loss to General Ledger, and Accounts Payable to the invoice.
- Emailed reports were tested with the mail call intercepted. No real mail was sent, and a queued `Email Queue` row carries no company (System Manager only).
- Consolidated reports are Phase 5.
