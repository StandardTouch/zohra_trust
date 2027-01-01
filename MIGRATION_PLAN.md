# Migration plan: existing site to company mode

Not performed. Nothing on the existing site has been changed. Facts below come from a read-only session on `zohra-v16.localhost` on 27 December 2026. Re-run the preflight before acting; records may have changed.

## What is there now

| | Zohra Destitute Home | Zohra Minority Girls Hostel |
|---|---|---|
| Parent company | none | none |
| Trust Unit Profile | **missing** | Hostel, Hostel Store - ZMH |
| Accounts / warehouses / cost centres | 75 / 5 / 2 | 95 / 6 / 2 |
| Bank Account | none | 1 |
| GL entries (debit = credit) | 0 | 97 (39,54,133.84) |
| Stock ledger entries | 0 | 184 |
| Purchase, Journal, Stock, Payment entries | 0 | 15, 12, 9, 1 |
| Students / enrollments | 0 / 0 | 50 / 89 |
| Employees | 0 | 4 |

- No parent group company exists. Both units are outside any hierarchy.
- Global Defaults names Zohra Destitute Home as the default company, although it has no transactions.
- Cross-company link checks (purchase item warehouse and expense account, journal account, stock warehouse, attendance enrollment): no mismatches.
- No User Permission on Company. No Accounting Period.
- Neither company has a Letter Head.

## Dependencies that must survive

Accounts, warehouses, cost centres, Bank Account, payment mode mappings and item defaults are referenced by name from posted documents. None of them is renamed, moved or recreated. Submitted documents are never edited.

## Safe hierarchy configuration

1. Create the group company (for example "Zohra Trust", Is Group, INR) on the Company form. It gets its own chart and no transactions.
2. For each unit, on the Company form, set Parent Company to the group and tick Allow Account Creation Against Child Company. ERPNext does not rewrite an existing chart when a parent is set later. Without the tick, adding an account to the unit fails.
3. Do not add accounts on the group company afterwards without checking: ERPNext copies them into the children.
4. Trust Settings: choose the Parent Company. This cannot be cleared later.
5. Trust Settings, Set up a unit, for Zohra Destitute Home: read the preview. It keeps the existing company and adds what is missing. Its unit type, whether students live there and any sanction or grant are **not known** and must come from the trust.
6. Check units: both must show Ready.
7. Price lists: review each buying Price List and set its company or mark it shared, then choose each unit's Buying Price List (`Zohra-Trust-v16-Build-Kit/zohra-v16/PRICING_OWNERSHIP.md`). Until then, new purchases get no list price.

## Backup

Before step 1: database, public and private files (`bench --site <site> backup --with-files`), the app commit id, and the built assets. Copy the backup off the machine. Restore it on a separate throwaway site and compare counts, so the backup is known to work.

## Before and after reconciliation

Record both times and require no difference except the new records named above:

- Document counts per company and docstatus.
- GL debit, credit and balance per account.
- Stock quantity per item and warehouse.
- Student and enrollment counts per unit.
- Receipts and Payments Account and one Report Pack for April to September 2026.

## Procedure

1. Stop users and background workers.
2. Back up and verify (above).
3. Update the app, `bench --site <site> migrate`, `bench build --app zohra_trust`.
4. Configure the hierarchy (above).
5. Reconcile.
6. Start workers, let one ordinary user per role check both units, then reopen.

## Price lists and valuation

Before deployment, on the restored copy and read only:

1. Run `zohra_trust.api.prices.readiness`. Assign every buying price list that must stay in use.
2. Check Valid From on Item Prices. ERPNext sets it to the entry date, so a price does not value earlier postings.
3. Run `zohra_trust.api.prices.valuation_preflight`. Record the listed vouchers with quantity and rate.
4. Do not use Recreate Stock Ledgers on a listed item and warehouse without comparing with that record.

Deployment itself reposts nothing.

## Reports

After deployment, users with a selected company can run only the reports in `REPORT_COVERAGE.md`. Ask the trust which other reports they use before deploying. Prepared reports made earlier without a company are no longer listed while a company is selected.

## Rollback

Stop users and workers. Keep a copy of the failed database for study. Restore the pre-migration database and files, check out the recorded app commit, rebuild assets, reconcile against the "before" figures, then reopen. Entries made after cutover are not in the backup: list them from the failed copy and re-enter them by hand.

## Open questions for the trust

- What does Zohra Destitute Home track, and does it receive a grant?
- Does Zohra Trust itself have a bank account or entries?
- Should Global Defaults keep naming a default company?
