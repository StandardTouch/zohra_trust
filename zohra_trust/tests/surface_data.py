"""Fictional three-unit data for the company separation tests of ERPNext's own screens.

Every unit has the same names with different figures, and they share the item and the supplier.
`build` commits; `remove` takes away only what `build` made.
"""

import frappe

from zohra_trust.tests.helpers import make_unit, pay_expense, seed_stock

UNITS = {"Sel Unit A": "SUA", "Sel Unit B": "SUB", "Sel Unit C": "SUC"}
RICE = {"SUA": 250, "SUB": 180, "SUC": 75}
RATE = {"SUA": 40, "SUB": 50, "SUC": 60}
SPENT = {"SUA": 1100, "SUB": 2200, "SUC": 3300}
SHARED = ("Item", "Supplier", "Bank", "Mode of Payment", "Item Group")


def existing():
	return {doctype: set(frappe.get_all(doctype, pluck="name")) for doctype in SHARED}


def child(company, doctype, name_field, name, parent_field, **values):
	abbr = UNITS[company]
	full = f"{name} - {abbr}"
	if not frappe.db.exists(doctype, full):
		frappe.get_doc({"doctype": doctype, name_field: name, "company": company, parent_field: values.pop("parent"), **values}).insert()
	return full


def build():
	"""Returns what `remove` needs to know."""
	before = existing()
	for company, abbr in UNITS.items():
		make_unit(company, abbr)
		root_center = frappe.db.get_value("Cost Center", {"company": company, "is_group": 1})
		child(company, "Cost Center", "cost_center_name", "Kitchen", "parent_cost_center", parent=root_center)
		group = frappe.db.get_value("Warehouse", {"company": company, "is_group": 1})
		child(company, "Warehouse", "warehouse_name", "Pantry", "parent_warehouse", parent=group)
		expenses = frappe.db.get_value("Account", {"company": company, "root_type": "Expense", "is_group": 1, "parent_account": ["is", "set"]})
		child(company, "Account", "account_name", "Kitchen Expense", "parent_account", parent=expenses)

	rice = frappe.get_doc("Item", "Rice")
	supplier = frappe.get_doc("Supplier", "General Supplier")
	for company, abbr in UNITS.items():
		row = next((r for r in rice.item_defaults if r.company == company), None) or rice.append("item_defaults", {"company": company})
		row.default_warehouse = f"Pantry - {abbr}"
		row.buying_cost_center = f"Kitchen - {abbr}"
		row.expense_account = f"Kitchen Expense - {abbr}"
		if not any(r.company == company for r in supplier.accounts):
			supplier.append("accounts", {"company": company, "account": f"Creditors - {abbr}"})
	rice.save()
	supplier.save()

	for company, abbr in UNITS.items():
		seed_stock(abbr, company, "2026-04-02", {"Rice": (RICE[abbr], RICE[abbr] * RATE[abbr])})
		pay_expense(abbr, company, "2026-04-03", "Kitchen Expense", SPENT[abbr])
	frappe.db.commit()
	return before


def remove(before):
	companies = list(UNITS)
	for doctype, table in (
		("Stock Entry", "Stock Entry Detail"), ("Journal Entry", "Journal Entry Account"),
		("Purchase Invoice", "Purchase Invoice Item"),
		("Cash Bank Voucher", None), ("Material Consumption", "Material Consumption Item"),
	):
		names = frappe.get_all(doctype, {"company": ["in", companies]}, pluck="name") or [""]
		if table:
			frappe.db.delete(table, {"parent": ["in", names]})
		frappe.db.delete(doctype, {"name": ["in", names]})
	for doctype in ("GL Entry", "Stock Ledger Entry", "Payment Ledger Entry", "Bin"):
		frappe.db.delete(doctype, {"company": ["in", companies]})
	for doctype in ("Item Default", "Party Account", "Mode of Payment Account"):
		frappe.db.delete(doctype, {"company": ["in", companies]})
	for company in companies:
		for name in frappe.get_all("Bank Account", {"company": company}, pluck="name"):
			frappe.delete_doc("Bank Account", name, force=True, ignore_permissions=True)
		if frappe.db.exists("Trust Unit Profile", company):
			frappe.delete_doc("Trust Unit Profile", company, force=True, ignore_permissions=True)
		if frappe.db.exists("Company", company):
			frappe.delete_doc("Company", company, force=True, ignore_permissions=True)
	for doctype in SHARED:
		for name in existing()[doctype] - before[doctype]:
			frappe.delete_doc(doctype, name, force=True, ignore_permissions=True)
	frappe.db.commit()
