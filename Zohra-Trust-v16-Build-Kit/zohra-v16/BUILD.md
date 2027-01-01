# Build sequence and release gates

Read the user decisions in REQUIREMENTS.md first. Paths below are relative to the app package zohra_trust/ unless stated otherwise. Suggested internal names may adapt to the actual checkout. Keep public APIs compatible where practical. Work in reviewable slices and record actual evidence in STATUS.md.

## 0. Establish the baseline

Run bash zohra-v16/audit.sh from repository root. Review the hits, including custom whitelisted endpoints, query builders and downloads. It is an inventory, not proof of separation. Inspect installed Frappe and ERPNext v16 source for hook order, session lifecycle, default resolution, sharing, link searches, reports and permissions. Read the current tests and run the section 8.0 sandbox checks on a disposable site. Record pre-existing failures separately. Do not expose real student data in logs or fixtures.

Create a coverage table for each reachable surface with ownership source, server enforcement, UI behaviour, role requirements and a test ID. Include list, count, link, tree, global search, recent items, notifications, dashboard cards, document, timeline, attachment, print, email, report, export, import, REST, jobs and standard ERPNext custom queries. Flag any unsupported route explicitly. Do not claim complete coverage by inference.

## 1. Tree and onboarding

Inspect setup/create_unit.py, setup/master_data.py, setup/permissions.py, Trust Settings and Trust Unit Profile. The reviewed create_unit calls create_company(company, abbr) without a parent. Add a backward-compatible parent parameter and configurable root. Validate group, ancestry, unique abbreviation and currency. Verify native chart inheritance and allow_account_creation_against_child_company on the correct record against installed v16. Check inherited accounts before adding heads. Existing create_company returns early, so independently validate existing records. Never silently reparent an existing company.

Build an admin-only preview and setup flow using existing setup helpers. Validate ration warehouse, bank and cash mappings, payment modes, company accounts, cost centre, defaults, letterhead, profile capabilities and effective sanctions. Require actual inputs for new units. Make repeat runs safe and report conflicts. No duplicate shared suppliers or items. Invalidate picker caches after completion. Ship schema via the app and use repeatable patches. Test cases 01–03.

## 2. Session and company policy

Refactor utils/active_company.py and hooks.py around a single server resolver and explicit ownership policy. Keep whitelisted operations in api/. Use the installed session lifecycle to persist site, user and session-bound selection and revision on the server. Do not expose the session ID. Invalidate on login/logout, expiry, removal or changed eligibility. Revalidate before serving data. No process-global company state or global changes to user defaults.

| Operation | Contract |
|---|---|
| Bootstrap | Authenticated Desk user gets eligible company identifiers, labels, branding, current mode and revision. No operational records before selection |
| Switch | Authenticated POST with normal CSRF checks, target and expected revision. Validate eligibility and update atomically. Return new revision and scoped defaults. Reject conflicting switches |
| Resolve | Return exactly one validated leaf for operations. Reject missing context, forged company or stale revision. Permit only necessary login, boot, picker and setup paths before selection |
| Overview | Explicit read-only aggregate endpoint using permitted units and role checks. No arbitrary filters, writes or unrestricted queries |
| Job or integration | Pass validated company and actor explicitly, verify scope again on execution. No fallback to all data when browser headers are missing |

Treat X-Zohra-Company as an optional consistency signal only. Bind interactive writes to the originating revision. Verify before side effects and protect concurrent changes. Direct navigation and downloads may lack custom headers, so validate server context and document ownership independently. Use private cache controls or fully scoped cache keys for site, user, rights, context and filters. Vary alone cannot separate session data.

Use permission_query_conditions with safe values, document permission checks and lifecycle guards. Check v16 return semantics before adding wildcard has_permission callbacks. Preserve native decisions and avoid recursive permission resolution. Check persisted owner before updates as well as proposed values. Validate links and child rows on insert, save, submit, amend, cancel, delete, rename, import and bulk operations. Treat generated records as inheriting the source owner. Check utils/voucher.py and utils/consumption.py. Neither Administrator nor ignore_permissions should be the mechanism that selects company scope. Keep setup and internal operations explicit. Tests 04–12.

## 3. Reads, reports and outputs

Audit api/material_consumption.py copy_yesterday and existing_for_day, api/pending_work.py, api/report_pack.py, utils/report_pack.py and utils/report_pages.py. Check parent permissions before fetching child data. Enforce company on every direct read, including existence checks and counts. Validate profile permissions for shared embedded tables.

In trust_operations/report/receipts_and_payments_account replace the JS user default with active context. Also enforce scope inside server execution. Inspect standard General Ledger, Trial Balance, Balance Sheet, Profit and Loss, Accounts Payable, Purchase Register, Stock Balance and Stock Ledger. Handle company arrays, omitted filters, tree expansion, saved filters, drill-downs and reports with only warehouse filters. A path suffix check in guard_report cannot cover all execution paths. Verify prepared results and access again at download time. Restrict unverified routes for operational roles using supported extension points until covered. Document gaps rather than patching core. Tests 13–18.

## 4. Desk and defaults

Update public/js/company_login.bundle.js, company_mode.bundle.js, home_pending.bundle.js and existing step bars. Resolve defaults before dependent queries, validate again server-side, and do not overwrite existing records during refresh. Check purchase item rows, source and target warehouses, expense and payable accounts, mode of payment and letterhead. Never substitute another unit's default. Show an actionable setup message when missing.

Use revision notifications across tabs without broadcasting confidential data. Clear prior local documents, caches, breadcrumbs, filters and pending results. Discard late responses. Prefer a clean Desk reload with a validated route allowlist over partial state reuse. Restore only safe filters. Ensure stale tabs cannot silently submit or lose edits. Verify picker, keyboard focus, contrast, narrow screens and role-specific navigation. Tests 19–23.

## 5. Group overview and release

Implement the overview from REQUIREMENTS.md with period and as-of labels. Reconcile against each unit's own report with the same filters, rounding and cancellation rules. Exclude internal transfers from external-flow totals or label them separately. Tests 24–27 plus all earlier cases.

Run from the verified test bench with SITE explicitly set to a disposable test site. Confirm bench version and installed apps before migration. Adapt commands to the actual environment.

```bash
bench version
bench --site "${SITE:?Set the disposable test site}" list-apps
bench --site "${SITE:?}" migrate
bench build --app zohra_trust
bench --site "${SITE:?}" run-tests --module zohra_trust.tests.test_company_mode
bench --site "${SITE:?}" run-tests --module zohra_trust.tests.test_pending_work
bench --site "${SITE:?}" run-tests --app zohra_trust
```

Inspect tests/e2e_filed_half_year.py before running its documented entry point separately on isolated data. Run browser tests with ordinary roles, not only Administrator. Repeat migration and setup. Review old test_nothing_changes_without_the_header and test_unknown_company_is_ignored. Replace their HTTP expectations with session-based assertions and retain explicit noninteractive tests.

### Rollout plan to deliver with code

Provide a read-only preflight for tree conflicts, existing parent postings, blank owners, mismatched links, orphan records and missing defaults. Export counts only. Quarantine unresolved rows from operational views and require reviewed mapping before repair. Compare pre/post document counts, GL balances and stock by warehouse. Never rewrite submitted transactions. Rehearse backup and full restore including database, public/private files, app revisions and assets on an isolated copy. Release only after reconciliation and browser acceptance. For rollback stop writes and workers, preserve post-cutover evidence, restore matching app/assets and verified backup under change control, reconcile intervening writes before reopening. No automatic production deployment.
