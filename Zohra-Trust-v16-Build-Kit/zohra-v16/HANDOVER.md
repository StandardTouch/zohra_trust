# Development handover (1 January 2027)

## Start here

- Work in `/home/ameer/Desktop/frappe-bench-v16-dev/apps/zohra_trust`, branch `feature/advanced-company-mode-v16`.
- Do **not** work in `~/Desktop/frappe-bench/apps/zohra_trust` (old v15 copy) or `~/Desktop/frappe-bench-v16` (business bench).
- Read `CLAUDE.md`, `ZOHRA_BUILD_SPEC.md`, this file, then `STATUS.md`. `REQUIREMENTS.md` replaces spec section 11.

## Protect the business site

- Never migrate, reset, reinstall or modify `zohra-v16.localhost`, the business bench or its database without explicit approval.
- Never delete business records, or change live accounting or student data. Never repost business data.
- No deployment and no `git push` without approval. Never modify Frappe or ERPNext core.
- Never display, log or commit passwords or secrets. Girls' real names never enter Git.
- Never hardcode company names or sanctioned strength (`get_unit_sanction(company, date)`).
- Do not weaken tests to pass. Do not claim ERPNext-wide separation for unverified surfaces.

## Approved requirements (summary; full text in `REQUIREMENTS.md` and `CLAUDE.md`)

- Parent group Zohra Trust with unit companies, found dynamically. All operational users may select every unit; native roles still apply.
- A company is chosen per login session. The server enforces it. Switching never moves a stale form's data.
- INR, April to March, perpetual inventory off, expense at purchase, stock in quantities.
- Buying price lists belong to one company or are marked shared. Nothing is assigned automatically.
- Valuation belongs to company and warehouse. Posted values do not change. No silent zero, no other company's rate.
- Reports run within one company. Consolidation is Phase 5.
- Owner answers (2026-10-28): opening food stock follows system stock; only the administrator enters marks; students join only at the start of a year; grant is Rs 850 per student per month.

## Git

| Commit | Content |
|---|---|
| `8e08b66` | v16 base |
| `26f3303` | Phase 1: hierarchy and onboarding |
| `0e151b9` | Phase 2 and 2.1: session company context and ownership |
| `a539cfe` | Phase 3A and 3A.1: screens, stock, pricing (accepted baseline) |
| `676a0a8` | Phase 3A.2: hardening |
| `a944f6b` | Phase 3B: reports within the selected company (reviewed) |

Phase 3B is complete and committed. Nothing is pushed or deployed. `screenshots/` is untracked; keep it out of commits. Check `git status` for uncommitted handover edits.

## Architecture (in `zohra_trust/`)

| File | Role |
|---|---|
| `utils/company_context.py` | Selection `{user, company, revision}` per session in Redis |
| `utils/ownership.py` | Which company a record belongs to |
| `utils/active_company.py` | `auth_hooks` request check, permission query, `has_permission`, document guard |
| `utils/surfaces.py` | Standard ERPNext methods, shared master rows, item master rates |
| `utils/reports.py` | Report allowlist, filter checks, prepared and emailed reports |
| `utils/pricing.py` | Price lists, buying documents, valuation rules, ERPNext wrappers |
| `api/` | company (unit setup), prices (readiness, preflight), buying, stock, counts, queued |

Rules:

- Writes from a browser need the current revision header; a stale tab gets `CompanyChanged`.
- `has_permission` is not asked for Administrator; the request check and document guard cover that user.
- A report not in `reports.SAFE_REPORTS` is refused while a company is selected. Add one only with a test and a row in `REPORT_COVERAGE.md`.
- Without a selection (jobs, console) ERPNext behaviour applies, except the posting-rate rules.

## Runtime wrappers (`RUNTIME_REPLACEMENTS.md`)

- Six: `get_purchase_voucher_details`, `get_last_purchase_details`, `item_last_purchase_rate`, `_get_valuation_rate`, `stock_ledger.get_valuation_rate`, `insert_item_price`.
- Installed once, also `before_request` and `before_job`. Each calls ERPNext's own function on a site without the app and during install or migrate.
- Verified only with ERPNext 16.64.0 (`d22758970c`), Frappe 16.67.1 (`ecba56a120`).
- After an upgrade run `test_pricing_runtime` (fingerprints) and `test_valuation_history`.

## Development bench (`ENVIRONMENT.md`)

- `/home/ameer/Desktop/frappe-bench-v16-dev`: own Frappe, ERPNext, Python, assets, MariaDB 33999, Redis 13999, web 8007.
- Sites: `zohra-dev.localhost` (tests), `zohra-plain.localhost` (ERPNext without the app).
- A new test site also needs setup wizard, Fiscal Year 2025-2026 and a Trust Name in Trust Settings.
- Shared with the business bench: the `zohra_trust` Git object store and system binaries.
- MariaDB and Redis are running now.

## Commands (run in the bench folder)

```sh
./start.sh                      # MariaDB and Redis
./stop.sh                       # stop both
./frappe.sh build --app zohra_trust
./frappe.sh --site zohra-dev.localhost run-tests --app zohra_trust
./frappe.sh --site zohra-dev.localhost run-tests --module zohra_trust.tests.test_company_reports
sh browser/serve.sh 900         # web server only
browser/check.sh reports        # browser check of reports (fixtures, server, cleanup)
browser/check.sh onboard        # unit setup and price list dialogs
# filed half-year regression
printf "import sys; sys.path.insert(0,'browser')\nimport filed; filed.run()\n" | ./frappe.sh --site zohra-dev.localhost console
```

- The full suite takes about 10 minutes. Run one test command at a time on a site.
- A killed test run leaves fixtures. Check `Company` on the test site before the next run; only `Setup Co` should remain.
- `console` runs from `sites/`, so give the `browser` folder as an absolute path if the import fails.
- `browser/` is outside the repository. `check.sh reports` was run from there; `onboard` and the filed command were run from their earlier location.

## Test accounts (no passwords here)

- `Administrator` on the development sites. Password file: `run/admin-password` (do not print it).
- Ordinary accountant or operational users: temporary `zt-*@example.com` users, created and removed by the tests with roles such as Accounts User, Stock User, Purchase User, Store, Data Entry, Principal.
- No business site accounts are used.

## Current results

- Full suite: 262 tests passed (3B.1).
- Manual testing site: `zohra-uat.localhost`, port 8008, `UAT_GUIDE.md`. Seed: `zohra_trust/tests/uat_data.py` (that site only).
- Filed half-year: 209 of 213 match; the other 4 are the open ₹15,773.
- Browser: reports 76 checks, 0 failures (`check.sh reports` also starts a worker); onboarding 10 of 10 (not rerun).
- Report check overhead: about 6 ms and 6 queries.

## Phases

Done: 0, 1, 2, 2.1, 3A, 3A.1, 3A.2, 3B (reviewed). Next: 3B.1. Pending: 3C, 4 Desk, 5 Overview and release. Change Request 3 is in `BACKLOG_CR3.md`.

## Limitations

- 45 reports allowed; all return rows in tests. Figures reconciled for 12 and spot-checked for the former empty ones.
- Background export is refused while a company is selected.
- A test run that dies in `setUpClass` can leave an `Item Price` and `last_purchase_rate` on Rice, which fails `test_own_unit_answers`. Remove them.
- Dashboard charts, number cards, global search, data export and notifications are not checked.
- Report Builder reports were not tested one by one.
- Blocked: Item Wise Consumption and others (`REPORT_COVERAGE.md`).
- `Recreate Stock Ledgers` can change rates on entries without stock history. Run `api.prices.valuation_preflight` first.

## Open business questions

- ₹15,773: filed Food ₹5,63,825 and cash ₹33,677 against system ₹5,79,598 and ₹17,904. Needs the hostel's answer. Do not force it.
- Receipts and Payments treats opening entries (flagged, or against a Temporary account) as opening balance.
- Which reports besides the allowed ones does the trust use?
- A new Item Price is valid from today. Old postings without history need a backdated price or a typed rate.
- `Stock Settings.default_warehouse` is one for the whole site.
- Independent head-office accounting is unconfirmed (spec 11.6).

## Next checkpoint

Phase 3B.1 is done and waits for the owner's manual testing (`UAT_GUIDE.md`). Then Phase 3C (charts, number cards, global search, data export). Open role questions are in the guide's limitations.

Clean-install notes: a new site needs the setup wizard, Fiscal Year 2025-2026 and a Trust Name before units are set up. The setup wizard's company must then be marked as a group and chosen as Parent Company.

## Documents

Repository root: `CLAUDE.md`, `ZOHRA_BUILD_SPEC.md`, `ZOHRA_CHANGE_REQUEST_1.md` to `_3.md`, `MIGRATION_PLAN.md`, `README.md`, `docs/`.
`Zohra-Trust-v16-Build-Kit/zohra-v16/`: `STATUS.md`, `REQUIREMENTS.md`, `ACCEPTANCE.csv`, `ENVIRONMENT.md`, `PRICING_OWNERSHIP.md`, `RUNTIME_REPLACEMENTS.md`, `PHASE_3_COVERAGE.md`, `REPORT_COVERAGE.md`, `BACKLOG_CR3.md`, `BUILD.md`, `START.md`.
