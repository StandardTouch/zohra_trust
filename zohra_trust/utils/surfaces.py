"""ERPNext's own methods and shared-record forms, held to the selected company (spec 11).

Lists, link searches and trees are filtered by permission_query_conditions. Many ERPNext methods
instead read the record they are given by name, or query the database themselves, so what a
request asks for is checked before the method runs. Shared masters are sent to the desk without
other companies' rows, and get them back when they are saved.

Only requests are affected. Internal Python calls, jobs and scripts are not.
"""

import inspect
from urllib.parse import unquote

import frappe
from erpnext.stock.doctype.item import item as item_module

from zohra_trust.utils import company_context as ctx_service
from zohra_trust.utils import pricing
from zohra_trust.utils.ownership import company_field, company_rows

# ERPNext's request methods; company setup is administration, under native permissions
CHECKED = ("erpnext.", "frappe.desk.treeview.", "frappe.model.mapper.")
NOT_CHECKED = ("erpnext.setup.",)
NAMED_RECORDS = ("Warehouse", "Account", "Cost Center", "Bank Account")
# balances and quantities: never in setup mode or without a choice, whatever they are asked about
FIGURES = (
	"erpnext.accounts.utils.get_account_balances",
	"erpnext.accounts.doctype.journal_entry.journal_entry.get_default_bank_cash_account",
	"erpnext.accounts.doctype.payment_entry.payment_entry.get_account_details",
	"erpnext.accounts.doctype.payment_entry.payment_entry.get_party_details",
	"erpnext.stock.utils.get_stock_balance",
	"erpnext.stock.utils.get_latest_stock_qty",
	"erpnext.stock.get_item_details.get_bin_details",
	"erpnext.stock.get_item_details.get_projected_qty",
	"erpnext.stock.get_item_details.get_batch_qty",
	"erpnext.stock.get_item_details.get_valuation_rate",
	"erpnext.stock.doctype.stock_reconciliation.stock_reconciliation.get_stock_balance_for",
	"erpnext.stock.dashboard.item_dashboard.get_data",
	"erpnext.stock.dashboard.warehouse_capacity_dashboard.get_data",
)
# child tables of shared masters that hold one company's settings
ROW_TABLES = (
	"Item Default",
	"Item Reorder",
	"Item Tax",
	"Party Account",
	"Customer Credit Limit",
	"Mode of Payment Account",
	"Asset Category Account",
	"Accounting Dimension Detail",
	"Tax Withholding Account",
	"Workstation Operating Component Account",
)
# rows of these name no company: they belong to the company of the record they point at
LINKED_ROWS = {"Item Reorder": ("warehouse", "Warehouse"), "Item Tax": ("item_tax_template", "Item Tax Template")}
SHARED_MASTERS = (
	"Item",
	"Item Group",
	"Brand",
	"Supplier",
	"Supplier Group",
	"Customer",
	"Customer Group",
	"Mode of Payment",
	"Asset Category",
	"Accounting Dimension",
	"Tax Withholding Category",
	"Workstation Operating Component",
)
SAVES = ("frappe.desk.form.save.savedocs", "frappe.client.save")
# typed words: one may read like another company's warehouse or account and means nothing
TEXT_ARGUMENTS = {
	"txt", "description", "remarks", "user_remark", "narration", "title", "label", "item_name", "bill_no", "reference_no",
	"cheque_no", "terms", "notes", "note", "subject", "account_name", "warehouse_name", "cost_center_name",
}  # fmt: skip
MAP_WRAPPERS = ("frappe.model.mapper.make_mapped_doc", "frappe.model.mapper.map_docs")
# numbers on the item master that are one value for every company: last purchase rate is whichever unit bought
# last, and the two typed rates may hold any unit's price. Only a System Manager sees the typed ones.
TYPED_RATES = ("valuation_rate", "standard_rate")
# answers that can carry them
LIST_METHODS = ("frappe.client.get_list", "frappe.client.get_value", "frappe.desk.reportview.get", "frappe.desk.reportview.get_list", "resource")
# requests that sort, filter or group by a column, or write it to a file
COLUMN_METHODS = (*LIST_METHODS, "frappe.client.get_count", "frappe.desk.reportview.get_count", "frappe.desk.reportview.export_query")


def mine(context):
	return {context.company, frappe.flags.zohra_setup_company} - {None}


def asked(value, companies, names):
	"""Every `company` argument, and every string that can name a record, in a request's arguments, JSON included.

	A document sent as an argument says which of its fields are links; the rest of it is not a name.
	"""
	if isinstance(value, str) and value[:1] in ("{", "["):
		try:
			value = frappe.parse_json(value)
		except ValueError:
			pass
	if isinstance(value, dict):
		doctype = value.get("doctype")
		meta = isinstance(doctype, str) and frappe.db.exists("DocType", doctype, cache=True) and frappe.get_meta(doctype)
		for key, item in value.items():
			if key == "company" and isinstance(item, str) and item:
				companies.add(item)
			field = meta and meta.get_field(key)
			if field and field.fieldtype not in ("Link", "Dynamic Link", "Table", "Table MultiSelect"):
				continue
			if not field and key in TEXT_ARGUMENTS:
				continue
			asked(item, companies, names)
	elif isinstance(value, list | tuple):
		for item in value:
			asked(item, companies, names)
	elif isinstance(value, str) and 0 < len(value) <= 140:
		names.add(value)


def check_method(method, context, refuse):
	"""Refuse an ERPNext method that asks for another company, and give it ours where it asks for none."""
	if not method or not method.startswith(CHECKED) or method.startswith(NOT_CHECKED):
		return
	if method in FIGURES and context.mode != "work":
		refuse(None, context.company, context)
	companies, names = set(), set()
	asked({k: v for k, v in frappe.form_dict.items() if k != "cmd"}, companies, names)
	for company in companies - mine(context):
		refuse("record", company, context)
	refuse_names(names, context, refuse)
	if context.mode == "work" and not frappe.form_dict.get("company") and takes_company(method):
		frappe.form_dict["company"] = context.company


def refuse_names(names, context, refuse):
	"""Refuses strings that name another company's warehouse, account and the like, or its price list."""
	if not names:
		return
	for doctype in NAMED_RECORDS:
		filters = {"name": ["in", list(names)], "company": ["not in", [*mine(context), ""]]}
		for row in frappe.get_all(doctype, filters=filters, fields=["company"], limit=1):
			refuse(doctype, row.company, context)
	for name in frappe.get_all("Price List", filters={"name": ["in", list(names)]}, pluck="name"):
		if not pricing.usable(name, context.company):
			refuse("Price List", None, context)


def takes_company(method):
	try:
		return "company" in inspect.signature(frappe.get_attr(method)).parameters
	except Exception:
		return False  # not a module path: the request fails or is handled elsewhere


def source_documents(method):
	"""(DocType, [names]) a mapping request reads from, or (None, [])."""
	form = frappe.form_dict
	if method in MAP_WRAPPERS:
		method = form.get("method")
	if not method or not method.startswith("erpnext."):
		return None, []
	if form.get("dt") and form.get("dn"):  # Payment Entry and Payment Request
		return form.get("dt"), [form.get("dn")]
	names = form.get("source_names") or form.get("source_name")
	if not names:
		return None, []
	if isinstance(names, str):
		names = frappe.parse_json(names) if names[:1] == "[" else [names]
	if method.endswith(".make_return_doc"):
		return form.get("doctype"), names
	return frappe.unscrub(method.split(".")[-2]), names  # the mapper lives in its source's controller


def check_sources(method, context, refuse):
	"""Nothing is copied out of another company's document, and nothing is copied while only setting a unit up."""
	doctype, names = source_documents(method)
	if not names or not doctype or not frappe.db.exists("DocType", doctype, cache=True) or not company_field(doctype):
		return
	for row in frappe.get_all(doctype, filters={"name": ["in", names]}, fields=[f"{company_field(doctype)} as owner_company"]):
		if context.mode != "work" or row.owner_company != context.company:
			refuse(doctype, row.owner_company, context)
	frappe.flags.zohra_mapping = True


def hidden_rates():
	return ["last_purchase_rate"] if "System Manager" in frappe.get_roles() else ["last_purchase_rate", *TYPED_RATES]


def mark_item_rates(method, refuse_column):
	"""Notes which item master rates this answer must not carry, and refuses to sort or filter by them."""
	path = frappe.local.request.path.strip("/").split("/")
	form = frappe.form_dict
	doctype = form.get("doctype")
	if path[:2] == ["api", "resource"] and len(path) == 3:
		doctype, method = unquote(path[2]), "resource"
	frappe.local.zohra_no_rate = None
	if method == "erpnext.stock.get_item_details.get_item_details":
		if frappe.db.get_single_value("Buying Settings", "disable_last_purchase_rate"):
			frappe.local.zohra_no_rate = ["last_purchase_rate"]
		return
	if doctype != "Item" or method not in COLUMN_METHODS:
		return
	hidden = hidden_rates()
	used = " ".join(str(form.get(key) or "") for key in ("filters", "or_filters", "order_by", "group_by", "sort_by"))
	if method.endswith("export_query"):
		used += str(form.get("fields") or "")
	if field := next((name for name in hidden if name in used), None):
		refuse_column(field)
	if method in LIST_METHODS:
		frappe.local.zohra_no_rate = hidden


def blank_rates(value, fields):
	if isinstance(value, dict):
		if "keys" in value and "values" in value:  # the list view's compressed rows
			for index, key in enumerate(value["keys"]):
				if key in fields:
					for row in value["values"]:
						row[index] = 0
		for key, item in value.items():
			if key in fields:
				value[key] = 0
			else:
				blank_rates(item, fields)
	elif isinstance(value, list):
		for item in value:
			blank_rates(item, fields)


def limit_rows(method, context, refuse):
	"""A request that lists a company settings table on its own gets this company's rows only.

	Frappe applies list conditions to the parent of a child table, so no hook can do this.
	"""
	form = frappe.form_dict
	parts = [unquote(p) for p in frappe.local.request.path.strip("/").split("/")]
	doctype = form.get("doctype")
	for prefix in (["api", "resource"], ["api", "v1", "resource"], ["api", "v2", "document"]):
		if parts[: len(prefix)] == prefix and len(parts) > len(prefix):
			doctype = parts[len(prefix)]
			method = "resource" if len(parts) == len(prefix) + 1 else "row"
			name = parts[-1]
			break
	else:
		name = form.get("name")
	if doctype not in ROW_TABLES or not method:
		return
	column = next((f.fieldname for f in frappe.get_meta(doctype).get_link_fields() if f.options == "Company"), None)
	allowed = ["", *mine(context)]
	if method in ("row", "frappe.client.get") and isinstance(name, str):
		if column and (frappe.db.get_value(doctype, name, column) or "") in allowed:
			return
		refuse(doctype, None, context)
	if method not in ("resource", "frappe.client.get_list", "frappe.client.get_value", "frappe.client.get_count", "frappe.desk.reportview.get"):
		return
	if not column:  # rows that name no company cannot be told apart here
		refuse(doctype, None, context)
	filters = form.get("filters") or []
	if isinstance(filters, str) and filters[:1] in ("{", "["):
		filters = frappe.parse_json(filters)
	if isinstance(filters, str):
		filters = {"name": filters}
	if isinstance(filters, dict):
		filters = [[key, *(value if isinstance(value, list | tuple) else ("=", value))] for key, value in filters.items()]
	form["filters"] = frappe.as_json([*filters, [column, "in", allowed]])


def others_rows(doc, context):
	"""(table field, [rows of other companies]) for the company settings of a shared master."""
	for df, rows in company_rows(doc):
		if df.options in ROW_TABLES:
			yield df, [row for row, named, linked in rows if not (({named} - {None, ""}) | linked) <= mine(context)]


class SharedMaster:
	"""extend_doctype_class: every document API calls this just before it sends a document."""

	def apply_fieldlevel_read_permissions(self):
		context = ctx_service.request() and ctx_service.current()
		if context:
			for df, hidden in others_rows(self, context):
				if hidden:
					self.__dict__[df.fieldname] = [row for row in self.get(df.fieldname) if row not in hidden]
			# the supplier and customer forms add up every company's balances
			if (onload := self.get("__onload")) and onload.get("dashboard_info"):
				onload["dashboard_info"] = [row for row in onload["dashboard_info"] if row.get("company") in mine(context)]
			if self.doctype == "Item":
				self.last_purchase_rate = own_last_rate(self.name, context)
				for field in set(hidden_rates()) & set(TYPED_RATES):
					self.set(field, 0)
			elif self.doctype == "Supplier" and hidden_price_list(self.default_price_list, context):
				self.default_price_list = None
		super().apply_fieldlevel_read_permissions()

	def set_last_purchase_rate(self, new_name):
		with pricing.flag("zohra_all_companies", True):  # a rename keeps ERPNext's site-wide figure
			super().set_last_purchase_rate(new_name)


def own_last_rate(item_code, context):
	"""This company's last purchase rate per stock unit, for users who may see purchases."""
	if context.mode != "work" or not any(frappe.has_permission(d, "read") for d in ("Purchase Invoice", "Purchase Order")):
		return 0
	return item_module.get_last_purchase_details(item_code).get("base_net_rate") or 0


def hidden_price_list(name, context):
	return bool(name) and not pricing.usable(name, context.company)


def trim_rates(response, request=None):
	"""after_request, for the requests mark_item_rates noted."""
	if response and (fields := getattr(frappe.local, "zohra_no_rate", None)) and response.is_json:
		frappe.local.zohra_no_rate = None
		body = response.get_json(silent=True)
		blank_rates(body, fields)
		response.set_data(frappe.as_json(body, indent=None))


def trim_history(response, request=None):
	"""after_request: a shared record's change history names the settings rows of every company.

	Frappe builds it inside getdoc and savedocs with no hook, so it is taken out of the answer.
	"""
	if not response or not ctx_service.request() or not response.is_json or b'"versions"' not in response.get_data():
		return
	body = response.get_json(silent=True) or {}
	docinfo = body.get("docinfo") or {}
	doctype, versions = docinfo.get("doctype"), docinfo.get("versions")
	if not versions or doctype not in SHARED_MASTERS or not ctx_service.current():
		return
	tables = {df.fieldname for df in frappe.get_meta(doctype).get_table_fields() if df.options in ROW_TABLES}
	for version in versions:
		data = frappe.parse_json(version.get("data") or "{}")
		for key in ("added", "removed", "row_changed"):
			data[key] = [change for change in data.get(key) or [] if change[0] not in tables]
		version["data"] = frappe.as_json(data)
	response.set_data(frappe.as_json(body, indent=None))


def keep_hidden_rows(method, context):
	"""A saved form does not hold the rows it was never sent. Put them back, unchanged."""
	if method not in SAVES:
		return
	sent = frappe.parse_json(frappe.form_dict.get("doc") or "{}")
	doctype, name = sent.get("doctype"), sent.get("name")
	if doctype not in SHARED_MASTERS or sent.get("__islocal") or not name or not frappe.db.exists(doctype, name):
		return
	changed = False
	stored = frappe.get_doc(doctype, name)
	# fields the form was sent blank or with this company's own figure go back as they are stored
	if doctype == "Item":
		for field in hidden_rates():
			if field in sent:
				sent[field], changed = stored.get(field), True
	if doctype == "Supplier" and not sent.get("default_price_list") and hidden_price_list(stored.default_price_list, context):
		sent["default_price_list"], changed = stored.default_price_list, True
	for df, hidden in others_rows(stored, context):
		rows = sent.get(df.fieldname) or []
		# a request that names any of them is changing them, and the document check refuses that
		if hidden and not {row.name for row in hidden} & {row.get("name") for row in rows}:
			rows = rows + [row.as_dict() for row in hidden]
			for idx, row in enumerate(rows, 1):
				row["idx"] = idx
			sent[df.fieldname] = rows
			changed = True
	if changed:
		frappe.form_dict["doc"] = frappe.as_json(sent)
