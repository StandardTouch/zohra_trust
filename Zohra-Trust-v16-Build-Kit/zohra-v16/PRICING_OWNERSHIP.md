# Pricing, valuation and purchase history: who owns what (Phase 3A.1)

Approved by the owner on 1 January 2027.

## Policy

| Shared by all companies | One company's |
|---|---|
| Item code, name, description, group, UOMs; supplier master; buying price lists marked shared | Purchase history and rates, last purchase rate, stock quantity and valuation, warehouses, expense accounts, cost centers, item defaults, buying price lists not marked shared and their Item Prices |

## Setting up price lists

1. Open **Price List** as a System Manager. For each buying list, fill **Only for Company**, or tick **Shared by All Companies**.
2. In that company, open **Trust Unit Profile** and choose **Buying Price List**. It must be that unit's own list or a shared one.
3. Enter prices as **Item Price** while working in that company. Prices of a shared list can be entered from any company.

A buying list with neither a company nor the shared tick cannot be used in any company. Nothing is assigned automatically: existing lists, Standard Buying included, stay unassigned until someone reviews them. Until then a new purchase has no price list and no list price.

Selling-only price lists are not separated.

## Which list a purchase gets

1. The supplier's default list, if this company may use it.
2. Otherwise the unit's Buying Price List.
3. Otherwise the site default (Buying Settings), if this company may use it.
4. Otherwise none.

A list chosen by hand that belongs to another company is refused. A list ERPNext filled in by itself is replaced.

## Last purchase rate

The latest submitted Purchase Order, Receipt or Invoice **of the document's company**, by date. ERPNext's other rules are unchanged: returns, free items, internal suppliers and the current document are excluded, and the rate is converted by UOM and currency. A company that never bought the item gets 0, never another company's rate.

The field `Item.last_purchase_rate` is still ERPNext's single site-wide figure. It is not rewritten on switching. Item forms show the selected company's rate (0 for users who may not read purchases) and lists show 0.

## Valuation

- Stock item: the Bin of the company's warehouse. No stock there means 0. The rate typed on the Item is not used as a fallback on screen.
- Non-stock item: average of this company's submitted Purchase Invoices.
- Posting (stock ledger): ERPNext's algorithm and ledger history are unchanged. Only when the ledger has no history, the rate comes from the company's buying price list, then the shared ones: valid on the posting date, in the company's currency, never a supplier's negotiated price. Shared lists that disagree give no price. See `RUNTIME_REPLACEMENTS.md`.
- A stock receipt or count with no rate and no authorised price is refused, unless zero valuation is allowed on the row.
- Posted ledger values are kept on repost.

## A purchase never writes into a shared list

ERPNext can add or update an Item Price from a transaction (Stock Settings). This is blocked for shared lists, so one company's negotiated rate does not reach the others. A company's own list is updated as before.

## Setting up and checking

**Trust Settings > Set up a unit** has a **Buying price list** step: create a list for the unit, use its own list, use a shared list, or continue without one after a warning. **Trust Settings > Check price lists** reports lists assigned to no company, lists both shared and owned, disabled lists, companies without a list and wrong mappings, and previews a change of owner before making it.

## How it is done

`utils/pricing.py` wraps six ERPNext functions. See `RUNTIME_REPLACEMENTS.md`.
