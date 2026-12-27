# Implementation record

Updated 27 December 2026. Nothing is committed, pushed or deployed.

| Slice | State | Revision and files | Tests and evidence | Open issues |
|---|---|---|---|---|
| 0 Baseline | Done | feature/advanced-company-mode-v16 from 8e08b66 | 130 tests passed, 0 failed, 0 skipped before any change; sandbox a to e passed | See notes |
| 1 Onboarding | Reviewed | Local commit on the feature branch | 154 tests passed, 0 failed, 0 skipped; ZT-01 partial, ZT-02 and ZT-03 passed | Phase 2 items |
| 2 Context | Pending | | | |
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

## Coverage of access surfaces

Today's enforcement is the browser header, `permission_query_conditions` and a document guard. "Gap" means not enforced or not verified. Source reading only unless a test is named.

| Surface | Ownership source | Server enforcement now | Phase, test |
|---|---|---|---|
| Lists, link search, list count | company field, `unit`, `home_unit` | query condition when header present (test_company_mode) | 2, ZT-04 to 08 |
| Open, save, submit, cancel, delete | same | guard when header present; skipped for ignore_permissions | 2, ZT-09 |
| Child table links (warehouse, account) | linked record | ERPNext's own checks only | 2, ZT-10 |
| Generated entries | source document | follow the source (ignore_permissions) | 2, ZT-11 |
| Jobs, scripts, API without header | none | gap: everything visible | 2, ZT-12 |
| copy_yesterday, existing_for_day, pending_work | company argument | gap for the first two | 3, ZT-13 |
| Report Pack preview and PDF, attachments | pack.company | gap: read permission only | 3, ZT-14 |
| Receipts and Payments report | filter | path-suffix check; omitted filter passes | 3, ZT-15 |
| General Ledger, financial statements | filter, build_match_conditions in some | gap: not verified | 3, ZT-15 |
| Trial Balance, AP, Purchase Register, Stock Balance, Stock Ledger | filter, own SQL | gap: not verified | 3, ZT-15 |
| Prepared reports, exports, print, email | source document | gap: not verified | 3, ZT-16 |
| Tree views, global search, recent, dashboards, number cards, notifications, timeline | mixed | gap: not verified | 3, ZT-17 |
| Shared Item, Supplier (child defaults) | child company rows | gap; ERPNext company_restriction hooks exist | 3, ZT-18 |
| Defaults on new forms | user default | header value set in browser only | 4, ZT-19 |
| Group overview | unit totals | not built | 5, ZT-24, 25 |

DocTypes with a Company link on the installed site: 129 with a `company` field (accounting, stock, buying, selling, HR, assets, projects and the app's own), plus `Student Enrollment.unit`, `Trust Student.home_unit`, and `represents_company` on Customer and Supplier; 16 child tables (among them Item Default, Mode of Payment Account, Party Account); 6 single tools (Payment Reconciliation, Bank Reconciliation Tool and others). `Trust School.company` is not ownership. `Trust Unit Profile.company` is.

## Rotating the test site's flow_server_secret (not done)

The secret authenticates Frappe's Flow daemon and its callbacks. The daemon reads `site_config.json` on every request, so it needs no restart. Web and worker processes cache site config for up to 60 seconds. Run on the bench, without printing the value:

    echo 'from frappe.installer import update_site_config; update_site_config("flow_server_secret", frappe.generate_hash(length=48))' | bench --site zohra-v16-test.localhost console

A Flow session running at that moment can fail its callback; start it again. Check `zohra-v16.localhost` and other sites only if their secrets were shown (they were not).

## Before migrating an existing site

Full plan: `MIGRATION_PLAN.md` at the repository root. Summary:

1. Back up. 2. Migrate (adds two fields, gives existing units a colour). 3. In Trust Settings, choose the Parent Company. Existing units are not under it: each must be reviewed and its Parent Company set by hand, or it will not be offered. Before a parent is chosen, only companies with a Trust Unit Profile are offered: on `zohra-v16.localhost` today that is one of two, so Zohra Destitute Home needs a profile (Set up a unit needs a parent first).

## Other

- Change request 3 gaps: `BACKLOG_CR3.md`.
- `e2e_filed_half_year.py` was not run; the filed-figure tests in the suite passed.
