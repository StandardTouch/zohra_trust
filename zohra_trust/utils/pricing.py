"""Buying prices, last purchase rates and valuation belong to one company (spec 11).

Price lists: a buying Price List is usable by the company it names (`custom_company`) or by every company when
`custom_shared` is ticked. One with neither is usable by none while working in a company.

ERPNext reads purchase history and valuation through module functions that take no company, and calls them from
Python, where no hook or method override reaches. `install` replaces exactly those five functions. Each replacement
keeps ERPNext's rules and adds the company. tests/test_company_pricing.py fails if ERPNext changes their signatures.
"""

from contextlib import contextmanager

import erpnext
import frappe
from erpnext.buying.doctype.purchase_order import purchase_order
from erpnext.stock import get_item_details, stock_ledger
from erpnext.stock.doctype.item import item as item_module
from frappe import _
from frappe.query_builder import Order
from frappe.query_builder.functions import Sum
from frappe.utils import flt

from zohra_trust.utils import company_context as ctx_service

BUYING_DOCUMENTS = ("Purchase Order", "Purchase Receipt", "Purchase Invoice", "Supplier Quotation", "Material Request")
PRICE_FIELDS = (
	"price_list_rate", "base_price_list_rate", "rate", "base_rate", "discount_percentage", "discount_amount",
	"margin_type", "margin_rate_or_amount", "rate_with_margin", "base_rate_with_margin", "last_purchase_rate",
)  # fmt: skip


def rate_company():
	"""Whose purchases count: the document's, else the selected company's. None: ERPNext's own behaviour."""
	if frappe.flags.zohra_all_companies:
		return None
	if frappe.flags.zohra_buying_company:
		return frappe.flags.zohra_buying_company
	context = ctx_service.current()
	return context and context.company


@contextmanager
def flag(name, value):
	previous = frappe.flags.get(name)
	frappe.flags[name] = value
	try:
		yield
	finally:
		frappe.flags[name] = previous


# --- price lists ---------------------------------------------------------------------------------


def usable(price_list, company):
	"""A selling-only list is not separated. A buying list must be this company's or shared."""
	row = frappe.db.get_value("Price List", price_list, ["buying", "custom_company", "custom_shared"], as_dict=True)
	return not row or not row.buying or bool(row.custom_shared) or row.custom_company == company


def usable_condition(company):
	return (
		"(ifnull(`tabPrice List`.buying, 0) = 0 or `tabPrice List`.custom_shared = 1"
		f" or `tabPrice List`.custom_company = {frappe.db.escape(company or '')})"
	)


def unit_price_list(company):
	name = frappe.db.get_value("Trust Unit Profile", company, "unit_buying_price_list")
	if name and frappe.db.get_value("Price List", name, "enabled") and usable(name, company):
		return name


def automatic(price_list, supplier=None):
	"""A price list nobody chose: ERPNext filled it in from a setting or from the supplier."""
	if price_list == frappe.db.get_single_value("Buying Settings", "buying_price_list"):
		return True
	return bool(supplier) and price_list == frappe.db.get_value("Supplier", supplier, "default_price_list")


def set_price_list(doc):
	"""Never another company's list: an automatic one is replaced, a chosen one is refused."""
	company = doc.get("company")
	if not company or not doc.meta.get_field("buying_price_list"):
		return
	name = doc.get("buying_price_list")
	if name and not usable(name, company):
		if not automatic(name, doc.get("supplier")):
			frappe.throw(_("Price List {0} is not a price list of {1}").format(name, company), title=_("Wrong Company"))
		name = None
	doc.buying_price_list = name or unit_price_list(company)
	if doc.buying_price_list and doc.meta.get_field("price_list_currency"):
		doc.price_list_currency = frappe.db.get_value("Price List", doc.buying_price_list, "currency")


class BuyingDocument:
	"""extend_doctype_class for BUYING_DOCUMENTS: rates and price lists are those of the document's company."""

	@contextmanager
	def _buying_company(self):
		with flag("zohra_buying_company", self.get("company") if rate_company() else None):
			yield

	def set_missing_values(self, *args, **kwargs):
		if not ctx_service.current():
			return super().set_missing_values(*args, **kwargs)
		with self._buying_company():
			set_price_list(self)  # before ERPNext fills rates from it
			super().set_missing_values(*args, **kwargs)
			set_price_list(self)  # ERPNext may have filled in the site-wide default

	def validate(self):
		if not ctx_service.current():
			return super().validate()
		with self._buying_company():
			set_price_list(self)
			super().validate()
			set_price_list(self)
			if frappe.db.get_single_value("Buying Settings", "disable_last_purchase_rate"):
				# ERPNext then leaves the item master's site-wide rate on the row
				for row in self.get("items"):
					if row.meta.get_field("last_purchase_rate"):
						row.last_purchase_rate = 0

	def get_last_purchase_rate(self):
		"""Purchase Order button. With no purchase of its own, a row keeps its price."""
		if not ctx_service.current():
			return super().get_last_purchase_rate()
		with self._buying_company():
			kept = [
				(row, {f: row.get(f) for f in PRICE_FIELDS})
				for row in self.get("items")
				if row.item_code and not item_module.get_last_purchase_details(row.item_code, self.name)
			]
			super().get_last_purchase_rate()
			for row, values in kept:  # ERPNext fell back to the item master's rate, which may be another company's
				row.update(values)

	# Item.last_purchase_rate stays ERPNext's site-wide figure; company screens never show it (utils/surfaces.py)
	def on_submit(self):
		with flag("zohra_all_companies", True):
			super().on_submit()

	def on_cancel(self):
		with flag("zohra_all_companies", True):
			super().on_cancel()


# --- the five ERPNext functions ------------------------------------------------------------------


def get_purchase_voucher_details(doctype, item_code, document_name=None):
	"""erpnext.stock.doctype.item.item, with the company."""
	parent = frappe.qb.DocType(doctype)
	child = frappe.qb.DocType(doctype + " Item")
	query = (
		frappe.qb.from_(parent)
		.inner_join(child)
		.on(parent.name == child.parent)
		.select(
			parent.name, parent.conversion_rate, child.conversion_factor, child.base_price_list_rate,
			child.discount_percentage, child.base_rate, child.base_net_rate,
		)
		.where(parent.docstatus == 1)
		.where(child.item_code == item_code)
		.where(child.is_free_item == 0)
		.where(parent.is_internal_supplier == 0)
	)  # fmt: skip
	if company := rate_company():
		query = query.where(parent.company == company)
	if document_name:
		query = query.where(parent.name != document_name)
	if doctype in ("Purchase Receipt", "Purchase Invoice"):
		query = query.where(parent.is_return == 0).select(parent.posting_date, parent.posting_time)
		query = query.orderby(parent.posting_date, parent.posting_time, parent.name, order=Order.desc)
	else:
		query = query.select(parent.transaction_date).orderby(parent.transaction_date, parent.name, order=Order.desc)
	return query.limit(1).run(as_dict=1)


def item_last_purchase_rate(name, conversion_rate, item_code, conversion_factor=1.0):
	"""erpnext ... purchase_order. No purchase in this company: 0, not the item master's rate."""
	details = item_module.get_last_purchase_details(item_code, name)
	rate = details.get("base_net_rate") if details else None
	if rate is None and not rate_company():
		rate = frappe.get_cached_value("Item", item_code, "last_purchase_rate")
	return flt(rate) * (flt(conversion_factor) or 1.0) / (flt(conversion_rate) or 1.0)


def get_valuation_rate_for_details(item_code, company, warehouse=None):
	"""erpnext.stock.get_item_details._get_valuation_rate: this company's stock and purchases only."""
	if warehouse:
		owner, is_group = frappe.get_cached_value("Warehouse", warehouse, ["company", "is_group"])
		if is_group or owner != company:
			return {"valuation_rate": 0.0}
	if frappe.get_cached_value("Item", item_code, "is_stock_item"):
		warehouse = warehouse or get_item_details.get_accessible_warehouse(
			get_item_details.get_default_warehouse(item_code, company)
		)
		# the item master's typed rate is one number for every company, so it is not a fallback
		return frappe.db.get_value(
			"Bin", {"item_code": item_code, "warehouse": warehouse}, ["valuation_rate"], as_dict=True
		) or {"valuation_rate": 0.0}
	row = frappe.qb.DocType("Purchase Invoice Item")
	invoice = frappe.qb.DocType("Purchase Invoice")
	rate = (
		frappe.qb.from_(row)
		.inner_join(invoice)
		.on(invoice.name == row.parent)
		.select(Sum(row.base_net_amount) / Sum(row.qty * row.conversion_factor))
		.where((row.docstatus == 1) & (row.item_code == item_code) & (invoice.company == company))
	).run()
	return {"valuation_rate": flt(rate[0][0]) if rate else 0.0}


def get_buying_price_per_stock_uom(item_code, currency):
	"""erpnext.stock.stock_ledger: a posting fallback. It knows no company, so only shared price lists count."""
	shared = frappe.get_all("Price List", filters={"custom_shared": 1, "buying": 1}, pluck="name")
	price = shared and frappe.db.get_value(
		"Item Price",
		{"item_code": item_code, "buying": 1, "currency": currency, "price_list": ["in", shared]},
		["price_list_rate", "uom"],
		as_dict=True,
	)
	if not price:
		return 0.0
	return flt(price.price_list_rate) / get_item_details.get_conversion_factor(item_code, price.uom)["conversion_factor"]


def insert_item_price(ctx):
	"""A transaction must not write its negotiated rate into a list that other companies read."""
	if rate_company() and ctx.price_list and frappe.db.get_value("Price List", ctx.price_list, "custom_shared"):
		return
	return ORIGINALS["insert_item_price"](ctx)


REPLACED = {
	"get_purchase_voucher_details": (item_module, get_purchase_voucher_details),
	"item_last_purchase_rate": (purchase_order, item_last_purchase_rate),
	"_get_valuation_rate": (get_item_details, get_valuation_rate_for_details),
	"get_buying_price_per_stock_uom": (stock_ledger, get_buying_price_per_stock_uom),
	"insert_item_price": (get_item_details, insert_item_price),
}
ORIGINALS = {}


def install():
	for name, (module, replacement) in REPLACED.items():
		if getattr(module, name) is not replacement:
			ORIGINALS[name] = getattr(module, name)
			setattr(module, name, replacement)


install()
