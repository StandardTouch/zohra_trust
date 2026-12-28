# Implementation record

Updated 28 December 2026. Phase 1 and Phase 2 with its hardening (2.1) are committed locally. Nothing is pushed or deployed.

| Slice | State | Revision and files | Tests and evidence | Open issues |
|---|---|---|---|---|
| 0 Baseline | Done | feature/advanced-company-mode-v16 from 8e08b66 | 130 tests passed, 0 failed, 0 skipped before any change; sandbox a to e passed | See notes |
| 1 Onboarding | Reviewed | Local commit on the feature branch | 154 tests passed, 0 failed, 0 skipped; ZT-01 partial, ZT-02 and ZT-03 passed | Phase 2 items |
| 2 Context and ownership, with 2.1 hardening | Done, waiting for review | Local commit on the feature branch | 190 tests passed, 0 failed, 0 skipped; ZT-04 to 12 and 21 passed, ZT-26 partial | Phase 3 gaps below |
| 3 Data access | Pending | | | |
| 4 Desk | Pending | | | |
| 5 Overview and release | Pending | | | |

## Where the code is

Development moved to an isolated bench, so the running `zohra-v16.localhost` is not affected.

- `~/Desktop/frappe-bench-v16-dev/apps/zohra_trust`: git worktree of the feature branch.
- `~/Desktop/frappe-bench-v16-dev/frappe.sh --site zohra-v16-test.localhost <command>` runs Frappe commands against it. Frappe, ERPNext and the Python environment are shared read-only with `frappe-bench-v16`. It uses its own redis (`redis-server --port 13999`), which must be running.
- `~/Desktop/frappe-bench-v16/apps/zohra_trust` is back on `version-16` with original code. This build kit is committed on the feature branch; the untracked copy in the original checkout is the old handoff and is no longer updated.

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
- Whitelisted methods that read by name with their own queries, including account and warehouse tree children, balances and item or party details.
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

## Rotating the test site's flow_server_secret (not done)

The secret authenticates Frappe's Flow daemon and its callbacks. The daemon reads `site_config.json` on every request, so it needs no restart. Web and worker processes cache site config for up to 60 seconds. Run on the bench, without printing the value:

    echo 'from frappe.installer import update_site_config; update_site_config("flow_server_secret", frappe.generate_hash(length=48))' | bench --site zohra-v16-test.localhost console

A Flow session running at that moment can fail its callback; start it again. Reviewed again in 2.1: the daemon is given the file and key name (`tenant_template` in `flow/daemon/lifecycle.py`), `callback.py` reads `frappe.conf`, and no restart is needed. That the daemon re-reads the file on each request was not observed running. The test site's config file lives in the original bench's sites folder, so rotation waits for the owner's go-ahead. Check `zohra-v16.localhost` and other sites only if their secrets were shown (they were not).

## Before migrating an existing site

Full plan: `MIGRATION_PLAN.md` at the repository root. Summary:

1. Back up. 2. Migrate (adds two fields, gives existing units a colour). 3. In Trust Settings, choose the Parent Company. Existing units are not under it: each must be reviewed and its Parent Company set by hand, or it will not be offered. Before a parent is chosen, only companies with a Trust Unit Profile are offered: on `zohra-v16.localhost` today that is one of two, so Zohra Destitute Home needs a profile (Set up a unit needs a parent first).

## Other

- Change request 3 gaps: `BACKLOG_CR3.md`.
- `e2e_filed_half_year.py` runs inside the suite (test_slice6).
- `company_login.bundle.js` is removed: the browser stores no selection.
