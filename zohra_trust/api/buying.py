"""ERPNext's party defaults for a buying form, with the selected company's price list."""

import frappe
from erpnext.accounts import party as erpnext_party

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
