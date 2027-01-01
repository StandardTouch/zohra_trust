# Manual acceptance testing

All data on this site is fictional. External email and the scheduler are off.

## Open, start and stop

- URL: http://zohra-uat.localhost:8008
- In `~/Desktop/frappe-bench-v16-dev`: `./uat.sh start`, `./uat.sh status`, `./uat.sh stop`. `./stop.sh` also stops MariaDB and Redis.
- After a reboot, `./uat.sh start` is enough.
- The UAT worker takes jobs of every site in the development bench. Stop it before running automated tests.
- Reset to the seeded state (discards everything you entered):

```sh
./uat.sh stop
./frappe.sh --site zohra-uat.localhost --force restore sites/zohra-uat.localhost/private/backups/20270101_142600-zohra-uat_localhost-database.sql.gz \
  --db-root-username root --db-root-password "$(cat run/db-root)"
./frappe.sh --site zohra-uat.localhost clear-cache
./uat.sh start
```

## Users

Passwords are in `~/Desktop/frappe-bench-v16-dev/run/uat-credentials.txt` (readable only by you, outside Git): `cat run/uat-credentials.txt`. The Administrator password is in `run/uat-admin-password`.

| User | Roles | Use for |
|---|---|---|
| uat.accountant@example.com | Accounts User and Manager, Purchase User and Manager, Stock User, Data Entry, Prepared Report User | bills, payments, vouchers, reports |
| uat.warden@example.com | Store, Data Entry | consumption, attendance, food statement |
| uat.trustee@example.com | Principal | review, submit or cancel others' entries |
| uat.auditor@example.com | Auditor | read only |
| uat.sysmanager@example.com | System Manager and operational roles | unit setup |

Every user can choose all three subsidiaries. Roles still limit what each one can do.

## Expected figures after seeding

Period 1 October to 31 December 2026. Opening balances are dated 30 September 2026.

| | Minority Girls Hostel (ZMH) | Destitute Home (ZDH) | Residential Centre - Demo (ZRD) |
|---|---|---|---|
| Colour | blue | green | purple |
| Opening cash / bank | 3,00,000 / 8,00,000 | 2,50,000 / 7,00,000 | 2,00,000 / 6,00,000 |
| Cash balance | 2,69,635 | 2,47,444 | 2,19,734 |
| Bank balance | 7,28,065 | 6,01,380 | 4,77,149 |
| Owed to suppliers | 34,496 | 29,576 | 37,328 |
| Rice in Hostel Store (kg) | 250 | 180 | 75 |
| Rice price in the unit price list (INR/kg) | 52 | 48 | 55 |
| Sugar, store / pantry (kg) | 5 / 4 | 8 / 4 | 11 / 4 |
| Daal in Hostel Store (kg) | 9 | 12 | 15 |
| Students | 42 | 36 | 31 |
| Food expenditure, October | 78,988 | 76,172 | 76,972 |
| Food expenditure, November | 79,426 | 76,550 | 77,250 |

Each unit has 24 submitted and 2 draft purchase invoices, 4 unpaid bills, 2 payment entries, 15 submitted and 1 draft cash/bank voucher, 12 submitted and 1 draft consumption entry, attendance for October and November (December in draft), and one Mid-term result sheet. 22 food items and 11 suppliers are shared.

## Tests

The figures below assume the order shown, on a freshly seeded site. Where a date is asked, use 1 January 2027.

| # | User | Steps | Expected result |
|---|---|---|---|
| 1 | Accountant | Log in. Choose Zohra Minority Girls Hostel. | Blue frame and name tab. Home shows "To do" items and the counts. |
| 2 | Accountant | Click the name tab. Choose each other subsidiary, confirm, then return. | Colour, counts and lists change with the unit. |
| 3 | Accountant | Open Chart of Accounts in ZMH, then ZDH. | Only accounts ending in the chosen unit's code. |
| 4 | Accountant | Open Warehouse (tree view). | Only the unit's Hostel Store and Kitchen Pantry and its standard warehouses. |
| 5 | Accountant | Stock Projected Qty, item Rice, in ZMH and ZDH. Open Item Price for Rice. | 250 kg and 52 in ZMH; 180 kg and 48 in ZDH. |
| 6 | Accountant, ZMH | New Purchase Invoice: supplier UAT Balaji Traders, tick Update Stock, store Hostel Store - ZMH, Rice 10 kg at 52. Save, submit. | Submitted. Rice in the store is 260 kg. |
| 7 | Accountant | On that invoice: Create, Payment. Mode Cash. Save, submit. | Invoice shows Paid. Cash is 2,69,115. |
| 8 | Accountant | New Cash Bank Voucher: Payment, Cash, head Miscellaneous - ZMH, 500. Submit. | A Journal Entry is linked. Cash is 2,68,615. |
| 9 | Warden, ZMH | New Material Consumption: Rice 8 kg. Submit. | Submitted; a Stock Entry is linked. |
| 10 | Accountant | Stock Balance or Stock Projected Qty, item Rice. | 252 kg. |
| 11 | Warden | New Boarding Attendance: January 2027, working days for both schools, Fill, Save. Change one girl's hostel days, save. | 42 girls; the grant follows the sanction in force. |
| 12 | Warden | New Food Expenditure Statement: December 2026, Fill, Save, Submit, confirm. | Total expenditure 79,864. Rice closing balance 250 kg. |
| 13 | Accountant | Receipts and Payments Account, 1 October to 31 December. Then Trial Balance, Balance Sheet, Profit and Loss, General Ledger, Accounts Payable, Day Book. Click an account or voucher number. | Opening balances are on the opening lines, no "Temporary Opening" receipt, both totals are equal. Drill-down stays in the unit. |
| 14 | Accountant | In Receipts and Payments Account: menu, Export, Excel. | A file with the same rows. |
| 15 | Accountant | Open a new Cash Bank Voucher in ZMH in one tab. Switch to ZDH in a second tab. Save in the first. | Refused with "Company Changed". Nothing is saved. |
| 16 | Auditor, then Warden | Auditor: try to create a voucher. Warden: open General Ledger. Warden: try to submit the December attendance draft. | All three refused. |
| 16a | Trustee | Submit the December attendance and the draft voucher. | Allowed. |
| 17 | System Manager | Trust Settings, Set up a unit: a new name and short code, Hostel, strength 20, grant 850, from 1 April 2026, bank name. Preview, then create. | The unit appears in the picker with its own accounts and warehouses. |

## Known limitations

- Data Entry and Store can change or submit only their own entries. Seeded drafts belong to Administrator; use the Trustee for them.
- The Principal role cannot open General Ledger, Trial Balance, Day Book or stock reports. A management user who needs them needs a role decision.
- The Auditor role opens accounting reports and lists, not the trust's own records (students, vouchers, attendance, statements, Receipts and Payments).
- The Accountant needs Data Entry for Cash Bank Voucher and Receipts and Payments.
- Item Wise Consumption is refused: it has no company filter. Use Stock Ledger, or Out Qty in Stock Balance.
- Dashboard charts, number cards, global search, data export and notifications are not checked for company separation (Phase 3C).
- Background export is refused while a company is selected.
- The INR 15,773 difference in the filed report is open. It is not part of this data.

## Defects

| # | Date | User and unit | Test | Steps | Expected | Happened | Screenshot | Severity (blocks / wrong figure / cosmetic) | State |
|---|---|---|---|---|---|---|---|---|---|
| | | | | | | | | | |
