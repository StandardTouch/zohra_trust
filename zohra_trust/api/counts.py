"""The linked-document counts on a form, for the selected company only."""

import frappe
from frappe.desk import notifications

from zohra_trust.utils import company_context
from zohra_trust.utils.ownership import company_field


@frappe.whitelist()
@frappe.read_only()
def get_open_count(doctype: str, name: str | int, items: str | list[str] | None = None):
	out = notifications.get_open_count(doctype, name, items)
	if company_context.current() is None or not out["count"]:  # Frappe gives up with an empty list on a slow count
		return out
	links = frappe.get_meta(doctype).get_dashboard_data()
	for row in out["count"]["external_links_found"]:
		# Frappe counts without permission conditions; rows found through child tables already apply them
		if "names" in row or not row.get("count") or not company_field(row["doctype"]):
			continue
		filters = notifications.get_dynamic_link_filters(row["doctype"], links, row["fieldname"]) or {}
		filters[row["fieldname"]] = name
		row["count"] = count(row["doctype"], filters)
		if row["open_count"]:
			row["open_count"] = count(row["doctype"], {**filters, **(notifications.get_filters_for(row["doctype"]) or {})})
	if not company_field(doctype):
		out.pop("timeline_data", None)  # the activity chart of a shared record adds up every company
	return out


def count(doctype, filters):
	return len(frappe.get_list(doctype, filters=filters, distinct=True, pluck="name", limit=100, order_by=None))
