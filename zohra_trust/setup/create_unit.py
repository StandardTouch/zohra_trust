import frappe
from frappe import _
from frappe.utils import getdate

from zohra_trust.utils.unit_accounts import pick_bank_ledger
from zohra_trust.utils.units import root_company


GENERAL_SUPPLIER = "General Supplier"
BANK_MODES = ("Cheque", "Bank Draft", "Wire Transfer")


def create_unit(
	company,
	abbr,
	unit_type="Hostel",
	sanctioned_strength=None,
	grant_rate=None,
	effective_from="2026-04-01",
	order_reference=None,
	bank_name="Hostel Bank",
	parent=None,
	tracks=None,
	colour=None,
	letter_head=None,
	bank_account=None,
):
	"""One-call site setup for a unit. Safe to run again: existing records are kept.

	A new company goes under `parent`, or the Parent Company in Trust Settings. An existing one is never moved.
	`tracks` overrides the profile's tracks_* flags, which otherwise follow the unit type.
	"""
	company = stored_company_name(company)
	create_company(company, abbr, parent or root_company())
	abbr = frappe.db.get_value("Company", company, "abbr")
	warehouse = create_warehouse("Hostel Store", company, abbr)
	create_supplier(GENERAL_SUPPLIER)
	create_accounts(company, abbr)
	create_cash_mode(company, abbr)
	if bank_account or needs_bank(company):
		create_bank_modes(company, create_bank(company, abbr, bank_name, bank_account))
	create_items(company, abbr, warehouse)
	if letter_head and not frappe.db.get_value("Company", company, "default_letter_head"):
		frappe.db.set_value("Company", company, "default_letter_head", letter_head)
	return create_profile(
		company, unit_type, warehouse, sanctioned_strength, grant_rate, effective_from, order_reference, tracks, colour
	)


def stored_company_name(company):
	"""The name as the existing company has it, whatever case or spaces were typed."""
	company = (company or "").strip()
	return frappe.db.get_value("Company", company, "name") or company


def needs_bank(company):
	"""False when the unit has a Bank Account and every bank mode already pays from somewhere."""
	mapped = frappe.db.count("Mode of Payment Account", {"company": company, "parent": ["in", BANK_MODES]})
	return mapped < len(BANK_MODES) or not frappe.db.exists("Bank Account", {"company": company, "is_company_account": 1})


def create_bank_modes(company, ledger):
	"""Cheque, bank draft and transfer pay from the unit's bank account; without it ERPNext stops with Missing Account.

	A mode that already names an account for the unit is left as it is.
	"""
	for name in BANK_MODES:
		if not frappe.db.exists("Mode of Payment", name):
			frappe.get_doc({"doctype": "Mode of Payment", "mode_of_payment": name, "type": "Bank"}).insert()
		mode = frappe.get_doc("Mode of Payment", name)
		if not any(row.company == company for row in mode.accounts):
			mode.append("accounts", {"company": company, "default_account": ledger})
			mode.save()


def create_company(company, abbr, parent=None):
	"""Make the company if it is not there, and say whether it was made."""
	if frappe.db.exists("Company", company):
		return False
	values = {
		"doctype": "Company",
		"company_name": company,
		"abbr": abbr,
		"default_currency": "INR",
		"country": "India",
		"enable_perpetual_inventory": 0,
	}
	if parent:
		# ERPNext copies the parent's chart, and lets this unit add its own heads only with the flag on the unit
		values.update(parent_company=parent, allow_account_creation_against_child_company=1)
	frappe.get_doc(values).insert()
	return True


def create_warehouse(name, company, abbr):
	full_name = f"{name} - {abbr}"
	if not frappe.db.exists("Warehouse", full_name):
		frappe.get_doc(
			{
				"doctype": "Warehouse",
				"warehouse_name": name,
				"company": company,
				"parent_warehouse": frappe.db.get_value("Warehouse", {"company": company, "is_group": 1, "parent_warehouse": ["is", "not set"]}),
			}
		).insert()
	return full_name


def create_supplier(name):
	if not frappe.db.exists("Supplier", name):
		group = frappe.db.get_value("Supplier Group", {"is_group": 0}) or "All Supplier Groups"
		frappe.get_doc({"doctype": "Supplier", "supplier_name": name, "supplier_group": group}).insert()


def create_profile(company, unit_type, warehouse, strength, rate, effective_from, order_reference, tracks=None, colour=None):
	if frappe.db.exists("Trust Unit Profile", company):
		return frappe.get_doc("Trust Unit Profile", company)
	hostel = unit_type == "Hostel"
	flags = {"tracks_residents": hostel, "tracks_food_statement": hostel, "tracks_results": hostel, **(tracks or {})}
	sanctions = []
	if strength:
		if rate is None:
			frappe.throw(_("Give the grant per student of {0}, or 0 if it receives no grant").format(company))
		sanctions.append(
			{
				"effective_from": getdate(effective_from),
				"sanctioned_strength": strength,
				"grant_rate": rate,
				"order_reference": order_reference,
			}
		)
	elif flags["tracks_residents"]:
		frappe.throw(_("Give the sanctioned strength of {0}").format(company))
	return frappe.get_doc(
		{
			"doctype": "Trust Unit Profile",
			"company": company,
			"unit_type": unit_type,
			**flags,
			"colour": colour,
			"ration_warehouse": warehouse,
			"sanctions": sanctions,
		}
	).insert()


# name, parent, root_type, order on the food statement, rp head in, rp head out
ACCOUNTS = [
	("Food", "Indirect Expenses", "Expense", None, None, "Food"),
	("Vegetables", "Indirect Expenses", "Expense", 1, None, "Food"),
	("Mutton", "Indirect Expenses", "Expense", 2, None, "Food"),
	("Milk", "Indirect Expenses", "Expense", 3, None, "Food"),
	("Fuel", "Indirect Expenses", "Expense", 4, None, "Fuel"),
	("Detergent", "Indirect Expenses", "Expense", None, None, "Detergent"),
	("Salaries", "Indirect Expenses", "Expense", 5, None, "Salaries"),
	("GESCOM", "Indirect Expenses", "Expense", 6, None, "GESCOM"),
	("Education", "Indirect Expenses", "Expense", None, None, "Education"),
	("Miscellaneous", "Indirect Expenses", "Expense", None, None, "Miscellaneous"),
	("Govt. grant received", "Indirect Income", "Income", None, "Govt. grant received", None),
	("Bank interest", "Indirect Income", "Income", None, "Bank interest", None),
	("Zohra trust", "Current Liabilities", "Liability", None, "Loan from Zohra trust", "Transfer to Zohra trust"),
]

# item, uom, expense account
STOCK_ITEMS = [
	("Rice", "Kg", "Food"), ("Jawar", "Kg", "Food"), ("S. Oil", "Kg", "Food"), ("Daal", "Kg", "Food"),
	("Sugar", "Kg", "Food"), ("Tamarind", "Kg", "Food"), ("Salt", "Kg", "Food"), ("G. Nut", "Kg", "Food"),
	("Chilli", "Kg", "Food"), ("Condiments", "Kg", "Food"), ("Onion", "Kg", "Food"), ("C. Oil", "Kg", "Food"),
	("T. Soap", "Nos", "Detergent"), ("W. Soap", "Nos", "Detergent"),
]  # fmt: skip
NON_STOCK_ITEMS = ["Vegetables", "Mutton", "Milk", "Fuel"]


def create_accounts(company, abbr):
	for name, parent, root_type, order, rp_in, rp_out in ACCOUNTS:
		existing = f"{name} - {abbr}"
		if frappe.db.exists("Account", existing):
			fill_report_fields(existing, order, rp_in, rp_out)
			continue
		frappe.get_doc(
			{
				"doctype": "Account",
				"account_name": name,
				"company": company,
				"parent_account": f"{parent} - {abbr}",
				"root_type": root_type,
				"account_type": "Expense Account" if root_type == "Expense" else "",
				"custom_on_food_statement": 1 if order else 0,
				"custom_statement_order": order,
				"custom_rp_head_in": rp_in,
				"custom_rp_head_out": rp_out,
			}
		).insert()


def fill_report_fields(account, order, rp_in, rp_out):
	"""Heads copied from the parent's chart, or made by hand, lack our report mappings. Set values are kept."""
	fields = ["custom_on_food_statement", "custom_statement_order", "custom_rp_head_in", "custom_rp_head_out"]
	have = frappe.db.get_value("Account", account, fields, as_dict=True)
	values = {f: v for f, v in (("custom_rp_head_in", rp_in), ("custom_rp_head_out", rp_out)) if v and not have[f]}
	# the statement tick is set only on a head nobody has configured, so an unticked one stays unticked
	if order and not any(have[f] for f in fields):
		values.update(custom_on_food_statement=1, custom_statement_order=order)
	if values:
		frappe.db.set_value("Account", account, values)


def create_cash_mode(company, abbr):
	"""Cash mode of payment pointing at the unit's cash account, so cash purchase invoices post."""
	mode = frappe.get_doc("Mode of Payment", "Cash") if frappe.db.exists("Mode of Payment", "Cash") else None
	if not mode:
		mode = frappe.get_doc({"doctype": "Mode of Payment", "mode_of_payment": "Cash", "type": "Cash"}).insert()
	if not any(row.company == company for row in mode.accounts):
		cash = frappe.db.get_value("Company", company, "default_cash_account") or f"Cash - {abbr}"
		mode.append("accounts", {"company": company, "default_account": cash})
		mode.save()


def create_items(company, abbr, warehouse):
	group = "Hostel Ration"
	if not frappe.db.exists("Item Group", group):
		frappe.get_doc({"doctype": "Item Group", "item_group_name": group, "parent_item_group": "All Item Groups"}).insert()
	rows = [(n, u, a, 1, i + 1) for i, (n, u, a) in enumerate(STOCK_ITEMS)]
	rows += [(n, "Nos", n, 0, None) for n in NON_STOCK_ITEMS]
	for code, uom, account, is_stock, order in rows:
		# a warehouse is set on every row, else Frappe fills the site's default one from another company
		defaults = {"company": company, "expense_account": f"{account} - {abbr}", "default_warehouse": warehouse}
		if frappe.db.exists("Item", code):
			item = frappe.get_doc("Item", code)
			if not any(row.company == company for row in item.item_defaults):
				item.append("item_defaults", defaults)
				item.save()
			continue
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": code,
				"item_group": group,
				"stock_uom": uom,
				"is_stock_item": is_stock,
				"custom_on_food_statement": 1 if is_stock else 0,
				"custom_statement_order": order,
				"item_defaults": [defaults],
			}
		).insert()


def create_bank(company, abbr, bank_name, chosen=None):
	"""The bank ledger the unit pays from, with a Bank Account on it. Existing ones are used as they are."""
	account = pick_bank_ledger(company, chosen)
	if not account:
		account = f"Bank - {abbr}"
		frappe.get_doc(
			{
				"doctype": "Account",
				"account_name": "Bank",
				"company": company,
				"parent_account": f"Bank Accounts - {abbr}",
				"account_type": "Bank",
				"root_type": "Asset",
			}
		).insert()
	if frappe.db.exists("Bank Account", {"company": company, "is_company_account": 1, "account": account}):
		return account
	if not bank_name:
		frappe.throw(_("Give the bank name for {0}").format(company))
	if not frappe.db.exists("Bank", bank_name):
		frappe.get_doc({"doctype": "Bank", "bank_name": bank_name}).insert()
	# Frappe names it "<account name> - <bank>", which a second ledger at the same bank would repeat
	name = f"{company} {abbr}" if frappe.db.exists("Bank Account", f"{company} - {bank_name}") else company
	frappe.get_doc(
		{
			"doctype": "Bank Account",
			"account_name": name,
			"bank": bank_name,
			"account": account,
			"company": company,
			"is_company_account": 1,
		}
	).insert()
	return account
