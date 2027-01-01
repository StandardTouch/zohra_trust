"""ERPNext's buying methods that need the selected company."""

import frappe
from erpnext.accounts import party as erpnext_party
from erpnext.controllers import accounts_controller

from zohra_trust.utils import company_context, pricing


@frappe.whitelist()
def get_party_details(**kwargs):
	kwargs.pop("cmd", None)
	out = frappe.call(erpnext_party.get_party_details, **kwargs)
	context = company_context.current()
	if not context or not out or "buying_price_list" not in out:
		return out
	# the supplier's own list where this company may use it, then the company's list, then a shared site default
	supplier = frappe.db.get_value("Supplier", kwargs.get("party"), "default_price_list")
	chosen = out["buying_price_list"]
	if not (supplier and chosen == supplier and pricing.usable(chosen, context.company)):
		chosen = pricing.unit_price_list(context.company) or (chosen if chosen and pricing.usable(chosen, context.company) else None)
	out["buying_price_list"] = chosen
	out["price_list_currency"] = chosen and frappe.db.get_value("Price List", chosen, "currency")
	return out


@frappe.whitelist()
def update_child_qty_rate(**kwargs):
	"""ERPNext's Update Items. It writes the site-wide last purchase rate from a lookup limited to one company."""
	kwargs.pop("cmd", None)
	out = frappe.call(accounts_controller.update_child_qty_rate, **kwargs)
	if kwargs.get("parent_doctype") == "Purchase Order":
		order = frappe.get_doc("Purchase Order", kwargs.get("parent_doctype_name"))
		pricing.write_site_wide_rate(order, is_submit=1)
	return out
