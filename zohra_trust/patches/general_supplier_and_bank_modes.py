import frappe

from zohra_trust.setup.create_unit import GENERAL_SUPPLIER, create_bank_modes


def execute():
	"""Supplier `Cash purchase` also serves cheque and bank purchases now; bank payment modes get the unit's account."""
	if frappe.db.exists("Supplier", "Cash purchase") and not frappe.db.exists("Supplier", GENERAL_SUPPLIER):
		frappe.rename_doc("Supplier", "Cash purchase", GENERAL_SUPPLIER, force=True)
		# the name shown on the supplier and on bills already entered
		frappe.db.set_value("Supplier", GENERAL_SUPPLIER, "supplier_name", GENERAL_SUPPLIER)
		frappe.db.set_value("Purchase Invoice", {"supplier": GENERAL_SUPPLIER}, {"supplier_name": GENERAL_SUPPLIER, "title": GENERAL_SUPPLIER})
	for unit in frappe.get_all("Trust Unit Profile", pluck="name"):
		abbr = frappe.get_cached_value("Company", unit, "abbr")
		if frappe.db.exists("Account", f"Bank - {abbr}"):
			create_bank_modes(unit, abbr)
