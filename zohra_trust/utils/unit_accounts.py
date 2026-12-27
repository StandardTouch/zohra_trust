"""Which existing ledger a unit's cash and bank payments use. Nothing here writes."""

import frappe
from frappe import _


def ledgers(company, account_type):
	return frappe.get_all(
		"Account", filters={"company": company, "account_type": account_type, "is_group": 0, "disabled": 0}, pluck="name", order_by="name asc"
	)


def bank_ledgers(company):
	"""(the bank ledgers to choose from, the configured default or None)."""
	linked = frappe.get_all(
		"Bank Account",
		filters={"company": company, "is_company_account": 1, "disabled": 0, "account": ["is", "set"]},
		fields=["account", "is_default"],
		order_by="account asc",
	)
	valid = ledgers(company, "Bank")
	names = [r.account for r in linked if r.account in valid] or valid
	default = next((r.account for r in linked if r.is_default and r.account in names), None)
	if not default:
		default = frappe.db.get_value("Company", company, "default_bank_account")
	return names, default if default in names else None


def bank_ledger_problem(company, chosen=None):
	"""Why no bank ledger can be picked without the administrator, or None."""
	names, default = bank_ledgers(company)
	if chosen:
		if chosen not in ledgers(company, "Bank"):
			return _("{0} is not a bank ledger account of {1}").format(chosen, company)
	elif not default and len(names) > 1:
		return _("{0} has several bank accounts. Choose one: {1}").format(company, ", ".join(names))


def pick_bank_ledger(company, chosen=None):
	"""The chosen ledger, else the configured default, else the only one, else None (make a new one)."""
	problem = bank_ledger_problem(company, chosen)
	if problem:
		frappe.throw(problem)
	names, default = bank_ledgers(company)
	return chosen or default or (names[0] if names else None)
