"""Replacements for ERPNext stock methods that add up every company's quantities."""

import erpnext
import frappe
from erpnext.stock.utils import get_latest_stock_qty as erpnext_latest_stock_qty
from frappe.core.doctype.user_permission.user_permission import get_user_permissions
from frappe.query_builder.functions import Sum

from zohra_trust.utils.active_company import require_company, working_company


@frappe.whitelist()
def get_latest_stock_qty(item_code: str, warehouse: str | None = None):
	company = working_company()
	if company and warehouse:
		require_company(frappe.db.get_value("Warehouse", warehouse, "company"))
	if not company or warehouse:  # ERPNext sums a group's warehouses and checks Warehouse user permissions
		return erpnext_latest_stock_qty(item_code, warehouse)
	frappe.has_permission("Item", "read", throw=True)
	bin = frappe.qb.DocType("Bin")
	query = frappe.qb.from_(bin).select(Sum(bin.actual_qty)).where((bin.item_code == item_code) & (bin.company == company))
	if get_user_permissions().get("Warehouse"):
		names = frappe.get_all("Warehouse", {"company": company}, pluck="name")
		permitted = [name for name in names if erpnext._is_within_user_permissions("Warehouse", name)]
		query = query.where(bin.warehouse.isin(permitted or [""]))
	return query.run()[0][0]
