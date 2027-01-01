# Phase 3A and 3A.1 coverage: standard ERPNext screens

Updated 1 January 2027. Source inspected: the installed Frappe 16.67.1 and ERPNext 16.64.0. Test data: three fictional units (Sel Unit A, B, C) with the same names, different figures, a shared item (Rice, 250 / 180 / 75 kg) and a shared supplier.

This is not ERPNext-wide separation. The open items are listed at the end.

## Where the rules live

| Short name | Mechanism |
|---|---|
| Lists | `permission_query_conditions` (`utils/active_company.query_conditions`), Phase 2 |
| Writes | document events (`active_company.guard`), Phase 2 |
| Method check | `utils/surfaces.check_method`, run by `check_request` before ERPNext and tree view methods: another company, or a warehouse, account, cost center or bank account of one, is refused; a missing `company` argument gets the selected one; balance and quantity methods need a unit in work mode |
| Shared rows | `utils/surfaces.SharedMaster` (`extend_doctype_class`) drops other units' rows before a document is sent; `keep_hidden_rows` puts them back on save |

Ownership source: `company` on the record (accounts, warehouses, cost centers, company bank accounts, Bin, ledger entries); for a settings row, the company it names or the company of the record it points at.

## Gaps confirmed before implementation

Each was reproduced over HTTP with unit A selected, for an ordinary user and for Administrator.

1. `get_latest_stock_qty` without a warehouse returned 505 kg, the sum of the three units.
2. Stock, balance and default methods answered for unit B when asked: `get_stock_balance`, `get_bin_details`, `get_projected_qty`, `get_item_details`, `get_party_details`, `get_company_default`; for Administrator also `get_account_balances` and `get_default_bank_cash_account`.
3. The same methods answered with no company selected.
4. A shared Item, Supplier or Mode of Payment was sent with every unit's default warehouse, accounts and cost center.
5. Direct requests for settings rows (`Item Default` and the like) returned every unit's rows.
6. Linked-document counts on a shared record counted all units.
7. A shared record's change history named other units' warehouses (found by the browser run).

Already separated by Phase 2: lists, link searches, tree children (returned empty for another unit), Bin and the stock dashboard query.

## Surfaces

"HTTP" means `tests/test_company_surfaces.py`. "Browser" means headless Chrome on the test site, units A, B, C, then A, as an ordinary user, and unit B as Administrator. Rows marked "3A.1" are tested in `tests/test_company_pricing.py`.

| Screen | Frontend entry point | Backend method | Existing before 3A | Gap | Solution | Test | Browser |
|---|---|---|---|---|---|---|---|
| Chart of Accounts | `account_tree.js` | `erpnext.accounts.utils.get_children`, `get_account_balances_coa` | Lists | Empty answer instead of refusal | Method check | HTTP | Checked |
| Add account, parent choice | tree dialog, Account form | `add_ac`, link search | Writes, Lists | None found | Method check | HTTP (A created; B and mixed refused) | Not clicked |
| Account balances | tree, forms | `get_account_balances` | None for Administrator | Answered for B | Method check | HTTP | Checked in tree |
| Cost Center tree and add | `cost_center_tree.js` | `get_children`, `add_cc` | Lists, Writes | Empty instead of refusal | Method check | HTTP | Tree checked |
| Warehouse tree and add | `warehouse_tree.js` | `warehouse.get_children`, `add_node` | Lists, Writes | Same | Method check | HTTP | Tree checked |
| Expand all | tree views | `frappe.desk.treeview.get_all_nodes` | Lists | Same | Method check | HTTP | Checked |
| Tree company filter | `erpnext.utils.get_tree_options` | client only | Offered every company | Choices the server refuses | Offer the selected company only | server side by HTTP | Checked |
| Account, warehouse, cost center, bank account search | link fields | `search_link`, `controllers.queries.warehouse_query` | Lists | None | - | HTTP | Checked |
| Warehouse, account, Bin lists | list views | `frappe.client.get_list` | Lists | None | - | HTTP | Search only |
| Stock quantity of an item | forms, Work Order | `get_latest_stock_qty` | None | Summed all units | Override (`api/stock.py`) | HTTP | Server only |
| Stock balance of a warehouse | forms | `get_stock_balance`, `get_bin_details`, `get_projected_qty` | None | Answered for B | Method check | HTTP | Server only |
| Stock Balance page, item stock levels | `item_dashboard.js` | `item_dashboard.get_data` | Bin list conditions | None | - | HTTP | Checked (A shows 250 only) |
| Item form | Desk form | `getdoc`, `get_docinfo`, `frappe.client.get`, REST | None | Other units' rows and history | Shared rows, history trimmed | HTTP | Checked |
| Saving a shared record | Desk form | `savedocs` | Others' rows protected | Hidden rows would look deleted | Rows put back before save | HTTP | Server only |
| Supplier, Customer balances panel | form `onload.dashboard_info` | `get_dashboard_info` | None | One line per company | Shared rows filter | HTTP leak check (no balances in fixture) | Not checked |
| Linked counts | form dashboard | `get_open_count` | None | Counted all units | Override (`api/counts.py`) | HTTP | Server only |
| Purchase Invoice, Receipt, Order item | `buying.js` | `get_item_details` | None | Answered for B | Method check | HTTP | Defaults of the unit checked |
| Stock Entry item | `stock_entry.js` | `get_warehouse_details`, document `get_item_details` | Writes | Answered without a choice | Method check | HTTP | Account and cost center checked |
| Stock Reconciliation | form | `get_stock_balance_for`, `get_items` | Writes | Same class as above | Method check | Not dedicated | Form opened only |
| Payment Entry | form | `get_party_details`, `get_account_details`, `get_company_defaults` | Writes | Same | Method check | party details by HTTP | Cash and payable of the unit |
| Journal Entry bank or cash | form | `get_default_bank_cash_account` | None for Administrator | Answered for B | Method check | HTTP | Not opened |
| Cash Bank Voucher | our form | link search; `utils/voucher.money_account` | Unit checks in controller | None | - | HTTP save and submit | Not dedicated |
| Material Consumption | our form | `utils/consumption` | Unit store from the profile | Store blank on a new form until saved | Form shows the unit's store | HTTP: save, submit, copy yesterday, stock, cancel | Checked for A, B, C, including submit and cancel |
| Company defaults | client scripts | `get_company_default` | None | Answered for B | Method check | HTTP | - |
| Item Default, Party Account, Mode of Payment Account rows | API, client scripts | `get_list`, `get_value`, `get`, REST | None (Frappe checks the parent) | All units listed | `surfaces.limit_rows` | HTTP | - |
| Accounting dimensions | forms | dimension defaults on a shared record | Others' rows protected | Rows sent to all units | Shared rows | Coverage test only; no custom dimension was made | Not checked |
| Cached results after switching | browser | full page load on switch; `Vary` header | Phase 2 | None found | - | stale revision by HTTP | A, B, C, A clean |
| Setup-only unit | picker | as above | Setup DocTypes only | Balance methods answered | Refused outside work mode | HTTP | Not repeated |

## Phase 3A.1: pricing, valuation, mapping

The owner approved the pricing policy on 1 January 2027: see PRICING_OWNERSHIP.md.

Confirmed in the installed source before the fix: last purchase rate and non-stock valuation ignore the company; the posting fallback reads any buying Item Price; a mapping request is stopped only by the permission check, which Administrator skips.

Found while testing: ordinary users could not map their own documents (Purchase Order to Receipt or Invoice was refused), because ERPNext asks for "create" before the new document has a company. Present since Phase 2.

| Surface | Method | Gap | Solution |
|---|---|---|---|
| Last purchase rate on a row | `get_item_details`, `item_last_purchase_rate`, `PurchaseOrder.get_last_purchase_rate` | Any company's purchase, else the item master | Company of the document; 0 when it never bought |
| Item form and lists | `getdoc`, `get_list`, `get_value`, REST, report view | One site-wide figure | Form shows the company's rate, lists show 0 |
| Valuation on screen | `_get_valuation_rate` | Non-stock averaged all companies; stock fell back to the typed rate | Company filter; no fallback |
| Posting fallback price | `get_buying_price_per_stock_uom` | Any price list | Shared lists only |
| Transaction writes a price | `insert_item_price` | Could write into a list others read | Blocked for shared lists |
| Price List, Item Price | lists, documents, item prices tab | Every company's prices | Company or shared mark; others refused or hidden |
| Buying form defaults | boot defaults, `get_party_details`, document controllers | Site-wide price list | Unit's list, see PRICING_OWNERSHIP.md |
| Mapping from a document | `make_mapped_doc`, `map_docs`, direct `make_*`, `make_return_doc`, `get_payment_entry` | Administrator could read another company's source | Source's company checked before the method runs |
| Linked counts by name | `get_open_count` | Administrator could ask about another company's document | Refused |
| Method check false positives | `utils/surfaces.asked` | Typed text matching another unit's record name was refused | Only link fields of a sent document; text arguments skipped |
| Explicit warehouse | `get_latest_stock_qty` | Relied on the method check | The method checks the owner itself; Warehouse User Permissions apply to the total |

Browser: price list, rate, last purchase rate, warehouse, expense account, cost center, Rice quantity, Material Consumption and refused mapping for A, B, C, A and for B as Administrator.

## Shared record history

Settings changes and the activity chart stay hidden on shared records. Version rows are kept and nothing is deleted. Showing each company its own history needs a filtered history view: planned for Phase 3D.

## Open questions for the owner

- `Item.valuation_rate` and `Item.standard_rate` are one typed number for all companies. Posting still uses them when a warehouse has no history.
- `Stock Settings.default_warehouse` is one warehouse for the site.
- Company restriction rows on Items and parties still name the companies they apply to.

## Not covered (Phase 3B and later)

- Reports, including Item Prices, Item-wise Purchase History, Supplier ledgers and every standard ledger and stock report.
- Export, print, PDF, data export, attachments, and report or list views that join a shared record's settings rows.
- Global search, recent records, workspace charts, number cards, notifications, emails.
- Background jobs and prepared reports.
- "Get items from" and similar methods that read documents by a list of names, other than the mapping calls above.
- Filtering a list on `Item.last_purchase_rate` still compares the site-wide figure.
- Blanket Orders, Pricing Rules, Supplier Quotation comparison, selling prices, manufacturing and point of sale were not audited.
- `Version` list itself (System Manager).
- Server code that falls back to the site's default company. Writes for a wrong company are still refused.
