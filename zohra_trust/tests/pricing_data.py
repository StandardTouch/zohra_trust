"""Fictional purchases and price lists on top of surface_data's three units (Phase 3A.1).

Purchases do not update stock, so each unit keeps its 250, 180 and 75 kg of Rice. The dates differ: Sel Unit B
bought Rice last, so a lookup that ignores the company answers 48 everywhere.
"""

import frappe

from zohra_trust.tests import surface_data
from zohra_trust.tests.surface_data import UNITS

A, B, C = UNITS
RICE_RATE = {A: 52, B: 48, C: 55}
RICE_DATE = {A: "2026-04-10", C: "2026-04-11", B: "2026-04-20"}
GAS_RATE = {A: 100, B: 200}  # a non-stock item, never bought by C
JAGGERY_RATE = 70  # bought by B only
BAG = 25  # kg of Wheat in a Bag; A buys it by the bag at 1000
PRICE = {"Zt Buy SUA": 50, "Zt Buy SUB": 46, "Zt Common": 60}
NEW = ("Item Price", "Price List", "Item", "UOM")  # removed in this order


def buy(company, date, item, qty, rate, **row):
	abbr = UNITS[company]
	doc = frappe.get_doc(
		{
			"doctype": "Purchase Invoice", "company": company, "supplier": "General Supplier", "posting_date": date,
			"bill_date": date, "set_posting_time": 1, "is_paid": 1, "mode_of_payment": "Cash",
			"cash_bank_account": f"Cash - {abbr}", "paid_amount": qty * rate,
			"items": [{"item_code": item, "qty": qty, "rate": rate, **row}],
		}
	)  # fmt: skip
	doc.insert()
	doc.submit()
	return doc


def order(company, item="Rice", qty=2, rate=10, submit=True):
	doc = frappe.get_doc(
		{
			"doctype": "Purchase Order", "company": company, "supplier": "General Supplier", "transaction_date": "2026-03-01",
			"schedule_date": "2026-03-01",
			"items": [{"item_code": item, "qty": qty, "rate": rate, "warehouse": f"Hostel Store - {UNITS[company]}"}],
		}
	)  # fmt: skip
	doc.insert()
	if submit:
		doc.submit()
	return doc


def build():
	new = {doctype: set(frappe.get_all(doctype, pluck="name")) for doctype in NEW}
	before = surface_data.build()
	if not frappe.db.exists("UOM", "Zt Bag"):
		frappe.get_doc({"doctype": "UOM", "uom_name": "Zt Bag"}).insert()
	group = frappe.db.get_value("Item", "Rice", "item_group")
	for name, stock, uoms in (("Zt Gas", 0, []), ("Zt Jaggery", 1, []), ("Zt Wheat", 1, [{"uom": "Zt Bag", "conversion_factor": BAG}])):
		frappe.get_doc(
			{"doctype": "Item", "item_code": name, "item_group": group, "stock_uom": "Kg", "is_stock_item": stock, "uoms": uoms}
		).insert()

	for name, company, shared in (("Zt Buy SUA", A, 0), ("Zt Buy SUB", B, 0), ("Zt Common", None, 1), ("Zt Unassigned", None, 0)):
		frappe.get_doc(
			{"doctype": "Price List", "price_list_name": name, "buying": 1, "currency": "INR", "custom_company": company, "custom_shared": shared}
		).insert()
	for price_list, rate in {**PRICE, "Zt Unassigned": 99}.items():
		frappe.get_doc({"doctype": "Item Price", "item_code": "Rice", "price_list": price_list, "price_list_rate": rate}).insert()
	for company, price_list in ((A, "Zt Buy SUA"), (B, "Zt Buy SUB"), (C, "Zt Common")):
		profile = frappe.get_doc("Trust Unit Profile", company)
		profile.unit_buying_price_list = price_list
		profile.save()

	for company in UNITS:
		buy(company, RICE_DATE[company], "Rice", 2, RICE_RATE[company])
	buy(A, "2026-04-25", "Rice", 1, 99).cancel()  # the latest, and cancelled
	for company, rate in GAS_RATE.items():
		buy(company, "2026-04-12", "Zt Gas", 1, rate)
	buy(B, "2026-04-13", "Zt Jaggery", 1, JAGGERY_RATE)
	buy(A, "2026-04-14", "Zt Wheat", 2, 1000, uom="Zt Bag", conversion_factor=BAG)
	frappe.db.commit()
	return before, new


def remove(state):
	before, new = state
	for doctype, table in (("Purchase Order", "Purchase Order Item"), ("Purchase Receipt", "Purchase Receipt Item")):
		names = frappe.get_all(doctype, {"company": ["in", list(UNITS)]}, pluck="name") or [""]
		frappe.db.delete(table, {"parent": ["in", names]})
		frappe.db.delete(doctype, {"name": ["in", names]})
	surface_data.remove(before)
	for doctype in NEW:
		for name in set(frappe.get_all(doctype, pluck="name")) - new[doctype]:
			frappe.delete_doc(doctype, name, force=True, ignore_permissions=True)
	frappe.db.commit()
