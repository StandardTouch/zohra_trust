# Approved company-mode changes | v16

## User contract

All operational users can select every configured subsidiary under Zohra Trust. Keep existing role and document restrictions for actions, reports, fields and modules. Do not add a per-user company whitelist or silently remove existing native restrictions. Report conflicting assignments for review. Selecting a unit changes the current working context only.

Zohra Trust is the group. Zohra Destitute Home and Zohra Minority Girls Hostel are the current operating units. Discover future non-group descendants dynamically using the configured root, company tree and ready Trust Unit Profiles. Never match company names, suffixes or colours in business logic. Exclude unrelated companies, incomplete units and intermediate groups. Explain setup problems to authorised administrators.

Assume group reporting only for this release. Section 11.6 leaves independent head-office accounting unconfirmed. Do not create head-office books or reclassify existing entries. Loans from and transfers to the trust remain unit-side postings through the existing liability account. Do not generate a second entry in the parent.

## Desk behaviour

1. New login opens a mandatory accessible picker. Show full names, logo or initials, stable colour, and separate read-only Group overview. No automatic last-company choice. Show a meaningful empty state. On reload preserve the validated selection for the same session.
2. Keep the active name visible on desktop and mobile. Use colour as a secondary cue. Hide and populate company, unit or home_unit on ordinary operational forms where safe. Use a locked visible value when needed for clarity. Preserve administration and intentional multi-company setup screens.
3. Confirm switching. Protect unsaved work in every tab. A stale form may preserve local edits for recovery but may never save into the newly selected company. One login session shares one selection across tabs. Separate device sessions remain independent.
4. Restore the same permitted list or report with dates preserved and all company-specific filters reset. Clear prior results before rendering. Forms return home. Old links offer an explicit switch when permitted. Never switch silently.
5. Reuse the workspace, pending work and step bars. Show role-appropriate actions and only features enabled by the active profile. Provide quick entry for admissions, attendance, consumption, bills, vouchers and reports. Dashboard figures must use live permitted data, show date range and distinguish zero from unavailable.
6. Group overview has a distinct read-only route and server operation. Show units side by side with date filters, students, attendance, purchases, food expense, bank balances and outstanding bills. Use the same sources as each unit report. Count unique students if identities support it, otherwise label summed enrolments. Label simple sums as unit totals, avoid double counting transfers and never claim statutory consolidation. Suppress restricted figures including derived totals. Drill-down uses the regular switch flow.

## Ownership rules

| Class | Scope |
|---|---|
| Direct company | Account, Warehouse, Cost Center, company Bank Account, Employee, accounting and stock documents, ledgers, purchasing, payment, reconciliation and accounting periods |
| Trust operations | Material Consumption, Cash Bank Voucher, Boarding Attendance, Food Expenditure Statement, Result Sheet of Inmates, Report Pack and Trust Unit Profile by company |
| Special | Student Enrollment by unit and Trust Student by home_unit. Preserve historical enrollment ownership and investigate legitimate transfers before enforcing link equality |
| Derived | Stock balances by Warehouse, child rows by parent, attachments and print by referenced document, report output by source filters and current rights |
| Shared | Item, Supplier, UOM, Item Group, Trust Class, Trust Exam, Trust Academic Year, Trust School and shared Trust Settings. Scope embedded company defaults, balances, dashboards and links separately |
| Administrative | Company tree, onboarding, shared master maintenance and configuration require existing admin rights. Ordinary company links expose only the active unit except the authorised selector |

A blank owner never makes an operational record shared. Inventory every other installed DocType reachable by staff and classify it before release. Handle party bank accounts separately from company banks. Shared master edits must preserve other companies’ hidden child rows. Make those tables read-only for ordinary users if a safe partial update is unavailable.

## Preserve business rules

Keep INR, April–March, perpetual inventory off, expense at purchase, quantities in stock and existing voucher, cancellation, closing, grant, attendance, results and filed PDF logic. Resolve sanctioned strength with get_unit_sanction(company, date). Preserve existing feature flags. No new inter-unit transfer workflow. Use native company defaults, item defaults and Mode of Payment accounts first. Extend Trust Unit Profile for missing unit preferences such as stable colour. Reuse Company logo and letterhead. Support independent numbering where configured without renaming posted documents.
