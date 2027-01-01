"""Buying prices, last purchase rates and valuation belong to one company (spec 11).

Price lists: a buying Price List is usable by the company it names (`custom_company`) or by every company when
`custom_shared` is ticked. One with neither is usable by none while working in a company.

ERPNext reads purchase history and valuation through module functions that take no company, and calls them from
Python, where no hook or method override reaches. `install` wraps exactly those named in TARGETS. Each wrapper
runs ERPNext's own function on a site without this app, and while the app is being installed or migrated.
Why each is needed, and how to check an ERPNext upgrade: Zohra-Trust-v16-Build-Kit/zohra-v16/RUNTIME_REPLACEMENTS.md.
"""

import functools
from contextlib import contextmanager

import erpnext
import frappe
from erpnext.buying import utils as buying_utils
from erpnext.buying.doctype.purchase_order import purchase_order
from erpnext.stock import get_item_details, stock_ledger
from erpnext.stock.doctype.item import item as item_module
from erpnext.stock.doctype.stock_entry import stock_entry
from erpnext.subcontracting.doctype.subcontracting_receipt import subcontracting_receipt
from frappe import _
from frappe.query_builder import Order
from frappe.query_builder.functions import Sum
from frappe.utils import flt, getdate, nowdate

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

	def set_last_purchase_rate(self):
		if not ctx_service.current():
			return super().set_last_purchase_rate()
		with self._buying_company():
			super().set_last_purchase_rate()

	# ERPNext writes Item.last_purchase_rate from inside submit and cancel, where the lookups above see one
	# company. That field stays ERPNext's site-wide figure (company screens never show it), so it is written
	# again afterwards. Nothing else runs without the company.
	def on_submit(self):
		super().on_submit()
		write_site_wide_rate(self, is_submit=1)

	def on_cancel(self):
		super().on_cancel()
		write_site_wide_rate(self, is_submit=0)


def write_site_wide_rate(doc, is_submit):
	if doc.doctype not in ("Purchase Order", "Purchase Receipt", "Purchase Invoice") or doc.get("is_return"):
		return
	if not rate_company():
		return  # nothing was filtered
	with flag("zohra_all_companies", True):
		buying_utils.update_last_purchase_rate(doc, is_submit)


def approved_price(item_code, company, posting_date=None, batch_no=None):
	"""The buying price per stock unit that may value this company's stock on that date, or None.

	The unit's own list decides; only when it has no price do the shared lists count, and they must agree.
	Never a supplier's or customer's negotiated price, never a list in another currency. Within a list the
	choice is ERPNext's own (valid on the date, batch first, then latest Valid From).
	"""
	currency = company and erpnext.get_company_currency(company)
	if not currency:
		return
	own = unit_price_list(company)
	shared = frappe.get_all("Price List", filters={"custom_shared": 1, "buying": 1, "enabled": 1}, pluck="name")
	for price_lists in ([own] if own else [], [name for name in shared if name != own]):
		rates = {
			flt(rate, 6)
			for name in price_lists
			if frappe.db.get_value("Price List", name, "currency") == currency
			for rate in list_rates(name, item_code, getdate(posting_date or nowdate()), batch_no)
		}
		if rates:
			return rates.pop() if len(rates) == 1 else None


def list_rates(price_list, item_code, posting_date, batch_no):
	"""This list's general price per stock unit. Several only if its other units of measure disagree."""
	stock_uom = frappe.get_cached_value("Item", item_code, "stock_uom")
	others = frappe.get_all("UOM Conversion Detail", {"parenttype": "Item", "parent": item_code, "uom": ["!=", stock_uom]}, ["uom", "conversion_factor"])
	rates = []
	for uom, factor in [(stock_uom, 1), *((row.uom, row.conversion_factor) for row in others)]:
		ctx = {"price_list": price_list, "uom": uom, "transaction_date": posting_date, "batch_no": batch_no}
		price = next((row for row in get_item_details.get_item_price(ctx, item_code, limit=None) if not row.packing_unit), None)
		if price and flt(price.price_list_rate) and flt(factor):
			rates.append(flt(price.price_list_rate) / flt(factor))
			if uom == stock_uom:
				break  # ERPNext prefers a price in the stock unit
	return rates


def posted_rate(item_code, warehouse, voucher_type, voucher_no, creation=None):
	"""The rate this voucher already has in the stock ledger, so that a repost cannot change it with today's
	price lists. None for an entry that is only being posted now."""
	filters = {"item_code": item_code, "warehouse": warehouse, "voucher_type": voucher_type, "voucher_no": voucher_no, "is_cancelled": 0}
	if creation:
		filters["creation"] = creation
	rate = voucher_no and frappe.db.get_value("Stock Ledger Entry", filters, "valuation_rate")
	if flt(rate):
		return flt(rate)
	if rate is not None and frappe.flags.through_repost_item_valuation:
		return 0.0


def missing_rate(item_code, company):
	frappe.throw(
		_(
			"No valuation rate for {0} in {1}: it has no stock history in this warehouse and no single price valid "
			"on the posting date in the company's buying price list or the shared ones. Enter the rate on the row, "
			"or add or correct an Item Price."
		).format(item_code, company),
		title=_("Valuation Rate Missing"),
	)


# --- the wrapped ERPNext functions ----------------------------------------------------------------
# Each takes ERPNext's own function first and calls it whenever the company rules do not apply.


def active():
	"""Only on a site that has this app, and never while it is being installed or migrated."""
	if frappe.flags.in_install or frappe.flags.in_migrate or frappe.flags.in_patch:
		return False
	return "zohra_trust" in frappe.get_installed_apps()


def get_purchase_voucher_details(original, doctype, item_code, document_name=None):
	"""erpnext.stock.doctype.item.item, with the company."""
	company = active() and rate_company()
	if not company:
		return original(doctype, item_code, document_name)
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
	query = query.where(parent.company == company)
	if document_name:
		query = query.where(parent.name != document_name)
	if doctype in ("Purchase Receipt", "Purchase Invoice"):
		query = query.where(parent.is_return == 0).select(parent.posting_date, parent.posting_time)
		query = query.orderby(parent.posting_date, parent.posting_time, parent.name, order=Order.desc)
	else:
		query = query.select(parent.transaction_date).orderby(parent.transaction_date, parent.name, order=Order.desc)
	return query.limit(1).run(as_dict=1)


def get_last_purchase_details(original, item_code, doc_name=None, conversion_rate=1.0, conversion_factor=1.0):
	"""ERPNext caches this for the request by its arguments, which name no company: one company's answer
	would be handed to the next lookup. Its own function is run without the cache."""
	find = original.__wrapped__ if active() else original
	return find(item_code, doc_name, conversion_rate, conversion_factor)


def item_last_purchase_rate(original, name, conversion_rate, item_code, conversion_factor=1.0):
	"""erpnext ... purchase_order. No purchase in this company: 0, not the item master's rate."""
	if not (active() and rate_company()):
		return original(name, conversion_rate, item_code, conversion_factor)
	details = item_module.get_last_purchase_details(item_code, name)
	return flt(details.get("base_net_rate")) * (flt(conversion_factor) or 1.0) / (flt(conversion_rate) or 1.0)


def get_valuation_rate_for_details(original, item_code, company, warehouse=None):
	"""erpnext.stock.get_item_details._get_valuation_rate: this company's stock and purchases only."""
	if not active():
		return original(item_code, company, warehouse)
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


def get_posting_rate(
	original, item_code, warehouse, voucher_type, voucher_no, allow_zero_rate=False, currency=None, company=None,
	fallbacks=True, raise_error_if_no_rate=True, batch_no=None, serial_and_batch_bundle=None, posting_datetime=None, creation=None,
):  # fmt: skip
	"""erpnext.stock.stock_ledger.get_valuation_rate. ERPNext's ledger history is used exactly as it is.

	Only its last resort is replaced: it reads the item master's typed rates and any company's Item Price.
	A rate already posted is kept. A zero that only this restriction would cause is refused.
	"""
	keywords = dict(
		currency=currency, company=company, batch_no=batch_no, serial_and_batch_bundle=serial_and_batch_bundle,
		posting_datetime=posting_datetime, creation=creation,
	)  # fmt: skip
	args = (item_code, warehouse, voucher_type, voucher_no, allow_zero_rate)
	if not active():
		return original(*args, fallbacks=fallbacks, raise_error_if_no_rate=raise_error_if_no_rate, **keywords)
	rate = original(*args, fallbacks=False, raise_error_if_no_rate=False, **keywords)
	if rate is not None:
		return rate
	if (rate := posted_rate(item_code, warehouse, voucher_type, voucher_no, creation)) is not None:
		return rate
	company = company or frappe.get_cached_value("Warehouse", warehouse, "company")
	keywords["company"] = company
	if fallbacks and (rate := approved_price(item_code, company, posting_datetime, batch_no)):
		return rate
	if allow_zero_rate or not raise_error_if_no_rate:
		return 0.0
	# refused where ERPNext refuses (perpetual inventory), and where it would have taken a rate we may not use
	if erpnext.is_perpetual_inventory_enabled(company) or (
		fallbacks and original(*args, fallbacks=True, raise_error_if_no_rate=False, **keywords)
	):
		missing_rate(item_code, company)
	return 0.0


def insert_item_price(original, ctx):
	"""A transaction must not write its negotiated rate into a list that other companies read."""
	if active() and rate_company() and ctx.price_list and frappe.db.get_value("Price List", ctx.price_list, "custom_shared"):
		return
	return original(ctx)


# --- stock documents: never a silent zero, never another company's rate ---------------------------


def validate_incoming_rates(doc, method=None):
	"""doc_events on Stock Entry (validate) and Stock Reconciliation (before_validate)."""
	if not active():
		return
	if doc.doctype == "Stock Entry":
		if doc.purpose != "Material Receipt":
			return  # every other purpose takes the rate of the stock it consumes
		for row in doc.items:
			if row.t_warehouse and not flt(row.basic_rate) and not row.allow_zero_valuation_rate:
				missing_rate(row.item_code, doc.company)
		return
	for row in doc.items:
		# ERPNext would read any company's Item Price, then the item master, for a row with no rate
		if not row.qty or row.valuation_rate not in ("", None) or row.get("allow_zero_valuation_rate"):
			continue
		history = {"item_code": row.item_code, "warehouse": row.warehouse, "is_cancelled": 0, "posting_date": ["<=", doc.posting_date]}
		if frappe.db.exists("Stock Ledger Entry", history):
			continue
		row.valuation_rate = approved_price(row.item_code, doc.company, doc.posting_date, row.get("batch_no")) or missing_rate(
			row.item_code, doc.company
		)


TARGETS = {
	# wrapper: ((module, name), ...). The first is where ERPNext defines it; the rest import it by name.
	get_purchase_voucher_details: ((item_module, "get_purchase_voucher_details"),),
	get_last_purchase_details: (
		(item_module, "get_last_purchase_details"),
		(buying_utils, "get_last_purchase_details"),
		(purchase_order, "get_last_purchase_details"),
	),
	item_last_purchase_rate: ((purchase_order, "item_last_purchase_rate"),),
	get_valuation_rate_for_details: ((get_item_details, "_get_valuation_rate"),),
	get_posting_rate: (
		(stock_ledger, "get_valuation_rate"),
		(stock_entry, "get_valuation_rate"),
		(subcontracting_receipt, "get_valuation_rate"),
	),
	insert_item_price: ((get_item_details, "insert_item_price"),),
}


def install(*args, **kwargs):
	"""Idempotent. Also the before_request and before_job hook, so it does not depend on who imports what first."""
	for wrapper, places in TARGETS.items():
		current = getattr(*places[0])
		installed = current if hasattr(current, "zohra_original") else bind(wrapper, current)
		for module, name in places:
			if getattr(module, name) is not installed:
				setattr(module, name, installed)


def bind(wrapper, original):
	@functools.wraps(original)
	def installed(*args, **kwargs):
		return wrapper(original, *args, **kwargs)

	installed.zohra_original = original
	installed.zohra_wrapper = wrapper
	return installed


install()
