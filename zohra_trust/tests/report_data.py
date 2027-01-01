"""Three fictional units with deliberately different figures, for the report tests.

Opening cash and bank, an unpaid supplier bill, a cancelled bill and journal, an entry in the year before,
a purchase order, and (from pricing_data) different stock quantities and purchase rates.
"""

import frappe

from zohra_trust.tests import pricing_data
from zohra_trust.tests.surface_data import UNITS

A, B, C = UNITS
OPENING = {A: 10_000, B: 20_000, C: 30_000}
BANK = {A: 4_100, B: 5_200, C: 6_300}
OUTSTANDING = {A: 1_234, B: 2_345, C: 3_456}
LAST_YEAR = {A: 111, B: 222, C: 333}
CANCELLED = 99_999
RECEIVABLE = {A: 4_321, B: 5_432, C: 6_543}
UNPOSTED = {A: 717, B: 828, C: 939}  # invoices whose payment ledger is then made to disagree
BUDGET = {A: 71_000, B: 82_000, C: 93_000}
LOTS = {A: 7, B: 8, C: 9}
CUSTOMER = "Zt Customer"


def journal(company, date, debit, credit, amount, **values):
	doc = frappe.get_doc(
		{"doctype": "Journal Entry", "company": company, "posting_date": date, **values,
		 "accounts": [{"account": debit, "debit_in_account_currency": amount}, {"account": credit, "credit_in_account_currency": amount}]}
	)  # fmt: skip
	doc.insert()
	doc.submit()
	return doc


def bill(company, date, qty, rate):
	abbr = UNITS[company]
	doc = frappe.get_doc(
		{"doctype": "Purchase Invoice", "company": company, "supplier": "General Supplier", "posting_date": date, "set_posting_time": 1,
		 "bill_date": date, "due_date": date, "items": [{"item_code": "Zt Gas", "qty": qty, "rate": rate, "cost_center": f"Kitchen - {abbr}"}]}
	)  # fmt: skip
	doc.insert()
	doc.submit()
	return doc


def purchasing(company, qty):
	"""A request, a quotation, an order and its receipt: one open chain for the purchasing reports."""
	abbr = UNITS[company]
	item = {"item_code": "Rice", "qty": qty, "warehouse": f"Hostel Store - {abbr}"}
	for doctype, values, row in (
		("Material Request", {"material_request_type": "Purchase", "transaction_date": "2026-05-07"}, {"schedule_date": "2026-05-09"}),
		("Supplier Quotation", {"supplier": "General Supplier", "transaction_date": "2026-05-07"}, {"rate": 11}),
		("Purchase Order", {"supplier": "General Supplier", "transaction_date": "2026-05-07", "schedule_date": "2026-05-09"}, {"rate": 12}),
	):
		doc = frappe.get_doc({"doctype": doctype, "company": company, **values, "items": [{**item, **row}]})
		doc.insert()
		doc.submit()
	receipt = frappe.get_doc(
		{"doctype": "Purchase Receipt", "company": company, "supplier": "General Supplier", "posting_date": "2026-05-08", "set_posting_time": 1,
		 "items": [{**item, "rate": 12, "purchase_order": doc.name, "purchase_order_item": doc.items[0].name, "qty": 1}]}
	)  # fmt: skip
	receipt.insert()
	receipt.submit()


def sale(company, date, rate):
	abbr = UNITS[company]
	doc = frappe.get_doc(
		{"doctype": "Sales Invoice", "company": company, "customer": CUSTOMER, "posting_date": date, "set_posting_time": 1, "due_date": date,
		 "items": [{"item_code": "Zt Gas", "qty": 1, "rate": rate, "cost_center": f"Kitchen - {abbr}"}]}
	)  # fmt: skip
	doc.insert()
	doc.submit()
	return doc


def receivables_budget_lots_and_shortage(company):
	"""One row each for the reports that the purchases above leave empty."""
	abbr = UNITS[company]
	sale(company, "2026-05-09", RECEIVABLE[company])
	# the comparison report lists only disagreements, so one is made by hand
	wrong = sale(company, "2026-05-10", UNPOSTED[company])
	frappe.db.set_value("Payment Ledger Entry", {"voucher_no": wrong.name}, {"amount": 1, "amount_in_account_currency": 1})
	budget = frappe.get_doc(
		{"doctype": "Budget", "company": company, "budget_against": "Cost Center", "cost_center": f"Kitchen - {abbr}",
		 "account": f"Cost of Goods Sold - {abbr}", "budget_amount": BUDGET[company], "from_fiscal_year": "2026-2027", "to_fiscal_year": "2026-2027"}
	)  # fmt: skip
	budget.insert()
	budget.submit()
	batch = frappe.get_doc({"doctype": "Batch", "batch_id": f"ZT-{abbr}", "item": "Zt Lot"}).insert()
	receipt = frappe.get_doc(
		{"doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "company": company, "posting_date": "2026-05-11", "set_posting_time": 1,
		 "items": [{"item_code": "Zt Lot", "qty": LOTS[company], "basic_rate": 5, "t_warehouse": f"Pantry - {abbr}",
		            "use_serial_batch_fields": 1, "batch_no": batch.name}]}
	)  # fmt: skip
	receipt.insert()
	receipt.submit()
	order = frappe.get_doc(
		{"doctype": "Sales Order", "company": company, "customer": CUSTOMER, "transaction_date": "2026-05-12", "delivery_date": "2026-05-20",
		 "items": [{"item_code": "Zt Jaggery", "qty": 1_000 + LOTS[company], "rate": 1, "warehouse": f"Pantry - {abbr}"}]}
	)  # fmt: skip
	order.insert()
	order.submit()


def batches(on):
	frappe.db.set_single_value("Stock Settings", "enable_serial_and_batch_no_for_item", on)


def build():
	had_batches = frappe.db.get_single_value("Stock Settings", "enable_serial_and_batch_no_for_item")
	state = pricing_data.build()
	batches(1)
	frappe.get_doc({"doctype": "Customer", "customer_name": CUSTOMER}).insert()
	group = frappe.db.get_value("Item", "Rice", "item_group")
	frappe.get_doc({"doctype": "Item", "item_code": "Zt Lot", "item_group": group, "stock_uom": "Kg", "has_batch_no": 1}).insert()
	for company, abbr in UNITS.items():
		cash, opening = f"Cash - {abbr}", f"Temporary Opening - {abbr}"
		bank = frappe.db.get_value("Account", {"company": company, "account_type": "Bank", "is_group": 0})
		journal(company, "2026-04-01", cash, opening, OPENING[company], is_opening="Yes")
		journal(company, "2026-05-03", bank, cash, BANK[company], voucher_type="Bank Entry", cheque_no=f"ZT-{abbr}", cheque_date="2026-05-03")
		journal(company, "2026-03-15", cash, opening, LAST_YEAR[company])
		journal(company, "2026-05-04", cash, opening, CANCELLED).cancel()
		bill(company, "2026-05-05", 1, OUTSTANDING[company])
		bill(company, "2026-05-06", 1, CANCELLED).cancel()
		purchasing(company, {A: 3, B: 4, C: 5}[company])
		receivables_budget_lots_and_shortage(company)
	frappe.db.commit()
	return state, had_batches


def remove(built):
	state, had_batches = built
	batches(had_batches)
	frappe.db.delete("Payment Ledger Entry", {"company": ["in", list(UNITS)]})
	tables = {"Material Request": "Material Request Item", "Supplier Quotation": "Supplier Quotation Item",
		"Sales Invoice": "Sales Invoice Item", "Sales Order": "Sales Order Item", "Budget": "Budget Distribution",
		"Serial and Batch Bundle": "Serial and Batch Entry"}  # fmt: skip
	for doctype, table in tables.items():
		names = frappe.get_all(doctype, {"company": ["in", list(UNITS)]}, pluck="name") or [""]
		frappe.db.delete(table, {"parent": ["in", names]})
		frappe.db.delete(doctype, {"name": ["in", names]})
	frappe.db.delete("Batch", {"item": "Zt Lot"})
	frappe.db.delete("Customer", {"name": CUSTOMER})
	pricing_data.remove(state)
