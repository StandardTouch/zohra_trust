# ERPNext functions wrapped at run time

Code: `zohra_trust/utils/pricing.py`. Tests: `zohra_trust/tests/test_pricing_runtime.py`.

Known-compatible revisions: ERPNext 16.64.0 (`d22758970c`), Frappe 16.67.1 (`ecba56a120`). No other revision is verified.

## Why wrappers are needed

ERPNext calls these functions from Python and passes no company. Hooks, `override_whitelisted_methods` and
`extend_doctype_class` cannot reach a module-level call. The alternatives considered are listed for each function.

| Function | ERPNext callers | Without the wrapper | Alternative and why it is not enough |
| --- | --- | --- | --- |
| `item.get_purchase_voucher_details` | `get_last_purchase_details` | Another company's last purchase is returned | None. The query has no hook |
| `item.get_last_purchase_details` | `buying.utils`, Purchase Order, `get_item_details` | ERPNext caches it for the request by arguments only, so one company's answer is given to the next | Clearing the request cache at each switch misses background jobs and multi-company code |
| `purchase_order.item_last_purchase_rate` | `get_item_details` | Falls back to the site-wide `Item.last_purchase_rate`; also cached by arguments | None |
| `get_item_details._get_valuation_rate` | `get_item_details` | Falls back to `Item.valuation_rate`; non-stock average covers all companies | Overriding `get_item_details` misses the Python callers and copies far more code |
| `stock_ledger.get_valuation_rate` | posting, reposting, `stock.utils`, Stock Entry, Subcontracting Receipt | Last resort reads `Item.valuation_rate`, `Item.standard_rate` or any company's Item Price | Document events run after the rate is already chosen |
| `get_item_details.insert_item_price` | `get_item_details` | A negotiated rate is written into a shared price list | Turning the setting off removes automatic price lists for every company |

`get_valuation_rate` keeps ERPNext's ledger history unchanged. It calls ERPNext with `fallbacks=False`, so the
valuation method is ERPNext's own. Only the last resort differs, described below.

## The rate of last resort

Used only when the stock ledger has no history for the item in the warehouse.

1. A rate this voucher already has in the ledger is kept, so a repost cannot change it.
2. Otherwise the unit's own buying price list, then the shared lists.
3. Otherwise nothing: see "Zero".

Price selection is deterministic:

- The list must be enabled, a buying list, and in the company's currency. No exchange rate is guessed.
- The price must be valid on the posting date (`Valid From`, `Valid Upto`). The last modified time is not used.
- Supplier and customer prices are never used for valuation.
- Within one list ERPNext's own order applies: the batch's price first, then the latest `Valid From`.
- A price in the stock unit is preferred. Other units are converted by the item's own conversion factors.
- Prices with a Packing Unit are ignored.
- The unit's own list decides. Shared lists count only when it has no price, and they must agree. Lists have no
  priority by name.

ERPNext sets `Valid From` to today on a new Item Price. A price entered today does not value an earlier posting.

## Zero

- A row with Allow Zero Valuation Rate posts zero as in ERPNext.
- The posting is refused when there is no authorised price and ERPNext would have used an unauthorised one
  (item master rate or another company's price), and always with perpetual inventory on.
- Where ERPNext itself had no rate, it still posts zero.

## Behaviour

- No selected company (jobs, console, patches): ERPNext's rules apply, except that the typed item rates and other
  companies' price lists are not used as a posting fallback. The company of the voucher decides.
- Site without `zohra_trust` in the same Python process: every wrapper calls ERPNext's own function. Checked once
  with two real sites in one process: a plain ERPNext site gave identical rates before and after installation.
- During install, migrate and patches: every wrapper calls ERPNext's own function.
- `install()` is idempotent. It also runs as `before_request` and `before_job`, so import order does not matter.
- The original is kept on each wrapper as `zohra_original`.

## Other non-native behaviour

- Submit and cancel of Purchase Order, Receipt and Invoice run with the company filter on. Afterwards the app
  writes `Item.last_purchase_rate` again from all companies, which is ERPNext's meaning of that field.
- `update_child_qty_rate` (Update Items) is overridden for the same reason.
- `Stock Entry` (Material Receipt) and `Stock Reconciliation` refuse a row that has no rate and no approved price,
  unless Allow Zero Valuation Rate is ticked.

## Risks

- An ERPNext upgrade can change a wrapped function. The fingerprint test fails when that happens.
- `Repost Item Valuation` keeps posted rates (`tests/test_valuation_history.py`). A backdated purchase still
  revalues later entries from that purchase, as in ERPNext.
- `Recreate Stock Ledgers` deletes the posted rate before recalculating. Entries without stock history can then
  get a different rate. Run `zohra_trust.api.prices.valuation_preflight` first, record the listed vouchers and
  their rates, and compare afterwards. No original data is reposted by this app.
- BOM costing reads `Item.valuation_rate` directly and is not covered. The trust does not use manufacturing.
- Another app that replaces the same function after `install` wins until the next request or job.

## Checking an ERPNext upgrade

1. Upgrade a copy of the development bench, never the business bench.
2. Run the modules `zohra_trust.tests.test_pricing_runtime` and `zohra_trust.tests.test_valuation_history`.
3. For each changed fingerprint, compare the old and new ERPNext function. Change the wrapper if the rules changed.
4. Search ERPNext for new `from ... import` lines of a wrapped name, and add them to `TARGETS`.
5. Run the full suite and the filed half-year test.
6. Update the fingerprints and the revision above.
