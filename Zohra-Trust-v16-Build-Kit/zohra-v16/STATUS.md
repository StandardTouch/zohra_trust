# Implementation record

Updated 1 January 2027. Start a new session with `HANDOVER.md`. Phase 1 and Phase 2 with its hardening (2.1) are committed locally (baseline 0e151b9). Phases 3A to 3B are committed locally; 3B (`a944f6b`) is reviewed. 3B.1 is done (`UAT_GUIDE.md`). Nothing is pushed or deployed.

| Slice | State | Revision and files | Tests and evidence | Open issues |
|---|---|---|---|---|
| 0 Baseline | Done | feature/advanced-company-mode-v16 from 8e08b66 | 130 tests passed, 0 failed, 0 skipped before any change; sandbox a to e passed | See notes |
| 1 Onboarding | Reviewed | Local commit on the feature branch | 154 tests passed, 0 failed, 0 skipped; ZT-01 partial, ZT-02 and ZT-03 passed | Phase 2 items |
| 2 Context and ownership, with 2.1 hardening | Done, waiting for review | Local commit on the feature branch | 190 tests passed, 0 failed, 0 skipped; ZT-04 to 12 and 21 passed, ZT-26 partial | Phase 3 gaps below |
| 3A Standard ERPNext screens | Approved direction | Local commit on the feature branch | 204 tests passed; see PHASE_3_COVERAGE.md | Its open list |
| 3A.1 Pricing, valuation, mapping | Done, waiting for review | Same commit | 221 tests passed, 0 failed, 0 skipped | Open questions in PHASE_3_COVERAGE.md |
| 3A.2 Architecture hardening | Done, waiting for review | Local commit on the feature branch | 248 tests passed, 0 failed, 0 skipped; filed half-year 209 of 213, INR 15,773 open | `RUNTIME_REPLACEMENTS.md`, `ENVIRONMENT.md` |
| 3B Reports | Done, reviewed | `a944f6b` | 259 tests passed, 0 failed; filed half-year 209 of 213; browser 76 checks; see `REPORT_COVERAGE.md` | INR 15,773 open; business report list to confirm; limitations in `HANDOVER.md` |
| 3B.1 Report corrections and manual UAT environment | Done, waiting for manual testing | Local commits on the feature branch | 262 tests passed, 0 failed; UAT site checked in headless Chrome; see `UAT_GUIDE.md` | Role gaps listed in the guide; INR 15,773 open |
| 4 Desk | Pending | | | |
| 5 Overview and release | Pending | | | |

## Where the code is

`~/Desktop/frappe-bench-v16-dev/apps/zohra_trust`, a git worktree of the feature branch, in an isolated bench: see `ENVIRONMENT.md`. The business bench stays on `version-16` with original code.

## Versions

Frappe 16.67.1, ERPNext 16.64.0, wkhtmltopdf 0.12.6, Python from the bench env. Test site `zohra-v16-test.localhost`: its own database, `allow_tests`, apps frappe, erpnext, zohra_trust, and before this work no students, vouchers, invoices or ledger entries. A backup was taken before the first test run (in the site's private backups).

## Sandbox checks (spec 8.0)

- a, b, c, e passed (rolled back).
- d (Kannada PDF) passes with the app's `.kn` font rule (Noto Sans Kannada). Without it, and with Lohit Kannada, wkhtmltopdf 0.12.6 segfaults. Existing behaviour.
- Found in ERPNext 16.64.0: an Accounting Period inserted by script without `closed_documents` fails (`bootstrap_doctypes_for_closing` reads attributes from a dict). Pre-existing, core, not changed.

## Performance, company picker (`units()`, one run each)

| Units | Before fix | After fix |
|---|---|---|
| 2 | 28 queries, 5.6 ms | 14 queries, 3.6 ms |
| 10 | 124 queries, 25.3 ms | 14 queries, 4.8 ms |
| 20 | 244 queries, 63.2 ms | 14 queries, 6.3 ms |

No cache was added.

## Phase 2 design

- `utils/company_context.py`: the selection and its revision, in redis under the site and a hash of the session id. Every request checks again that the company exists, is a ready unit (or may be set up) and is allowed by the user's Company permissions. Rules limited to one DocType ("applicable for") limit that DocType only, as in Frappe.
- `utils/ownership.py`: which field or link says who owns a record or a row.
- `utils/active_company.py`: list conditions, `has_permission`, document events and `check_request` (an `auth_hooks` entry, so it also runs for token callers).
- `api/queued.py`: replaces Frappe's entry points for Data Import, bulk submit/cancel/update, bulk delete and bulk workflow, so company and user travel inside the job.
- Lifecycle: a new login has no selection. Logout deletes it. It expires with the session. Clearing the site cache keeps it (ERPNext does that on ordinary saves). Losing or restarting redis drops it: users choose again and see nothing until they do.
- Token and script callers send `X-Zohra-Company` on every request.

### Revision and concurrency guarantees

- A browser write of an owned record, or of company rows in a shared record, must send the revision current in that session. Missing, wrong or old is refused with 409. Reads need none.
- A switch is atomic (redis watch): of several with one revision, one wins.
- A request reads the selection once. A switch that lands after that does not abort it: it finishes in the company it was validated against, never the new one.
- Not covered: writes made with `db.set_value` run no hook. `db_set` is covered through `before_change`.

### Setup mode

A System Manager may select a unit that is not ready yet: a non-group company below the parent company (any non-group company before one is chosen). Only setup records (accounts, warehouses, cost centres, bank accounts, profile, tax templates) are visible and writable. Reports, pending work and our operational methods refuse. Groups and outside companies cannot be selected; their Company form stays under native permissions.

Saving a Company as System Manager lets that request write that company's records, because ERPNext creates accounts, warehouses and a payment row while saving.

## Ownership policy

| Kind | Examples | Rule |
|---|---|---|
| `company` field | Account, Warehouse, invoices, entries, our unit records | only the selected company; blank means nobody's |
| Other field | `Trust Student.home_unit`, `Student Enrollment.unit` | same |
| Blank means shared | Communication, Email Account, Email Digest, Authorization Rule, Department, a party's own Bank Account | listed by name, nothing else; also for linked records |
| Child rows | invoice items, journal rows | follow the parent |
| Links | warehouse, account, cost centre on a document | must belong to the document's company |
| Link to a student | attendance, results, old enrollments | her unit, or a unit where she has an enrollment. A new enrollment: her unit only |
| Rows of shared records | Item Default, reorder levels, Party Account, Mode of Payment Account | owned by the company named or by the records pointed at. Only the selected company's rows may be added, changed or removed; a record holding others' rows cannot be deleted |
| Links inside those rows | warehouse, account, cost centre | must belong to the row's company |
| Shared records | Item, Supplier, Mode of Payment | visible to all |
| Administrative | Company, Trust Settings, Trust School | native permissions |

## Performance of company mode (median of 5, rolled-back data, parent company set)

| Action | Queries without and with | Time without and with |
|---|---|---|
| List Purchase Invoice | 1, 15 | 0.4, 4.8 ms |
| Load Purchase Invoice | 19, 32 | 7.0, 10.3 ms |
| Save Purchase Invoice, 10 rows | 112, 125 | 56.4, 59.4 ms |
| Search Warehouse | 1, 15 | 0.7, 5.0 ms |
| Search Account | 1, 15 | 1.0, 6.0 ms |
| Save a shared Item with company rows | 50 with | 15.2 ms |
| Switch company | 14 | 4.3 ms |

The extra cost is about 14 queries once per request (the ready-unit check). Nothing is queried per row. Not cached across requests, so a unit that stops being ready is refused at once.

## Not separated yet (do not claim full ERPNext separation)

- ERPNext reports: only the `company` filter is forced. Reports that ignore it are not verified.
- Whitelisted methods that read by name with their own queries. Phase 3A closed the tree, balance, stock, item and party detail ones; see PHASE_3_COVERAGE.md for the rest.
- Administrator skips `has_permission`: files, attachments, exports and print paths are not verified for that user.
- Attachments, global search, dashboards, number cards, recent records, notifications, emails.
- `db.set_value` and `db_set` run no hooks.
- Other queued jobs run without a context: submission queue (only if a form is set to queue), prepared reports (filters are checked when asked), ERPNext's own scheduled and repost jobs. Each works on a named document; company immutability and link checks still hold.
- `bench` commands and the console run without a context, by design.
- A queued job that may no longer run fails in the worker (Error Log). The Data Import stays Pending; no screen says why.
- A shared record's rows that name no company and point at nothing owned are treated as shared.
- Server-side `frappe.defaults` still gives the site's default company.
- `copy_yesterday`, `existing_for_day`, Report Pack and Receipts and Payments now refuse another company; ZT-13 to 15 are not formally tested.

DocTypes with a Company link on the installed site: 129 with a `company` field (accounting, stock, buying, selling, HR, assets, projects and the app's own), plus `Student Enrollment.unit`, `Trust Student.home_unit`, and `represents_company` on Customer and Supplier; 16 child tables (among them Item Default, Mode of Payment Account, Party Account); 6 single tools (Payment Reconciliation, Bank Reconciliation Tool and others). `Trust School.company` is not ownership. `Trust Unit Profile.company` is.

## The test site is shared by two benches

`frappe-bench-v16-dev/sites/zohra-v16-test.localhost` is a symbolic link to `frappe-bench-v16/sites/zohra-v16-test.localhost`. There is one `site_config.json`, one database and one set of files. A migrate, test run or config change from the development bench changes what the original bench sees under that name, including records our tests leave behind. Do not assume the two benches have separate test sites. Each bench still has its own redis cache and queues for it, so clear the cache on the bench being used. `zohra-v16.localhost` exists only in the original bench.

The development bench has its own `sites/assets/assets.json` and copies of our built scripts. When the original bench rebuilds its assets, desk pages served by the development bench lose their styles until that list is refreshed.

## flow_server_secret of the test site: rotated 28 December 2026

Done for `zohra-v16-test.localhost` only, with `frappe.installer.update_site_config` and a generated value, after checking that the link resolves to that one folder. Verified without printing either value: the value changed, every other key and the other site's config file are unchanged, the callback accepts the new value and rejects the old one, and the flow daemon's own token reader returns the new value from the file. The site had no Flow sessions. The daemon reads the file on each lookup and was not restarted.

## Unresolved business reconciliation: ₹15,773

The filed half-year pages show Food ₹5,63,825 and closing cash ₹33,677. The system computes ₹5,79,598 and ₹17,904. ZOHRA_BUILD_SPEC.md records the difference. 209 of 213 comparisons match and the other 4 are this one gap. It needs an answer from the hostel about the filed pages. No calculation, expectation or fictional amount was changed to force it. ZT-26 stays partial.

## Phase 3A: standard ERPNext screens

Details, gaps and open items: PHASE_3_COVERAGE.md. Screenshots (not committed): `screenshots/phase3a/`.

Median of 7 on the test site, as an ordinary user, three units of data. "Without" is the same call with no company mode.

| Action | Queries without, with | Time without, with |
|---|---|---|
| Open Chart of Accounts (roots and balances) | 3, 16 | 2.5, 7.7 ms |
| Expand an account node | 1, 8 | 0.8, 4.0 ms |
| Open Warehouse Tree | 1, 8 | 0.7, 3.8 ms |
| Search accounts | 1, 4 | 1.2, 2.5 ms |
| Search warehouses | 1, 4 | 0.8, 1.8 ms |
| Item dashboard data | 2, 12 | 1.5, 4.8 ms |
| Select an item in Purchase Invoice | 4, 10 | 1.7, 4.3 ms |
| Stock quantity of an item | 1, 7 | 0.1, 2.9 ms |
| Open a shared Item | 22, 27 | 6.4, 8.5 ms |
| Linked counts on an Item | 9, 15 | 3.3, 6.4 ms |
| Switch company | 3 with | 1.1 ms |

## Phase 3A.1: pricing, valuation and mapping

Policy and setup: PRICING_OWNERSHIP.md. Screenshots (not committed): `screenshots/phase3a1/`.

Median of 7 on the test site, as an ordinary user. "Without" is the same call with no company mode.

| Action | Queries without, with | Time without, with |
|---|---|---|
| Select an item in Purchase Order | 6, 15 | 7.8, 20.1 ms |
| Valuation rate | 4, 11 | 4.4, 12.7 ms |
| Supplier defaults | 16, 28 | 17.9, 34.4 ms |
| Map an order to a receipt | 45, 60 | 46.5, 56.6 ms |
| Open a shared Item | 22, 27 | 23.8, 28.2 ms |
| Item prices tab | 1, 9 | 1.8, 8.7 ms |

`bench build` run from the development bench also rewrites the original bench's `sites/assets/assets.json` and Frappe's island files, because both benches share the `frappe` app folder. On 1 January 2027 it did: the file names were unchanged and every entry of the original bench's list resolves. Do not build from the development bench while the original bench is in use.

## Before migrating an existing site

Full plan: `MIGRATION_PLAN.md` at the repository root. Summary:

1. Back up. 2. Migrate (adds the company and price list fields, gives existing units a colour). Then give every buying Price List its company or the shared mark (PRICING_OWNERSHIP.md). 3. In Trust Settings, choose the Parent Company. Existing units are not under it: each must be reviewed and its Parent Company set by hand, or it will not be offered. Before a parent is chosen, only companies with a Trust Unit Profile are offered: on `zohra-v16.localhost` today that is one of two, so Zohra Destitute Home needs a profile (Set up a unit needs a parent first).

## Other

- Change request 3 gaps: `BACKLOG_CR3.md`.
- `e2e_filed_half_year.py` runs inside the suite (test_slice6).
- `company_login.bundle.js` is removed: the browser stores no selection.
