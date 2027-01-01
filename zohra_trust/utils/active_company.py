"""Company mode (spec 11): what the server refuses outside the selected company.

The selection comes from utils/company_context.py, ownership from utils/ownership.py.
"""

from contextlib import contextmanager
from urllib.parse import unquote

import frappe
from frappe import _
from frappe.utils import cast

from zohra_trust.utils import company_context as ctx_service
from zohra_trust.utils import pricing, reports, surfaces
from zohra_trust.utils.company_context import HEADER, REVISION_HEADER
from zohra_trust.utils.ownership import (
	HISTORIC_LINKS,
	NOT_SEPARATED,
	SETUP_DOCTYPES,
	SHARED_WHEN_BLANK,
	company_field,
	company_rows,
	foreign_link,
	owned_parents,
)

IMPORT_START = "frappe.core.doctype.data_import.data_import.form_start_import"
# writes that can be queued before any document hook runs: method, and where the DocType is
SAVE_METHODS = ("frappe.desk.form.save.savedocs", "frappe.desk.form.save.cancel")
# reachable with no company: they are how one is chosen
OPEN_METHODS = (
	"zohra_trust.api.company.state",
	"zohra_trust.api.company.switch",
	"zohra_trust.api.company.units",
	"login",
	"logout",
)
# whitelisted methods that return the one document they are asked for by name
NAMED_DOCUMENT_METHODS = (
	"frappe.client.get",
	"frappe.desk.form.load.get_docinfo",
	"frappe.utils.print_format.download_pdf",
	"frappe.utils.weasyprint.download_pdf",
	"frappe.www.printview.get_html_and_style",
	"frappe.desk.notifications.get_open_count",
)
PRICES = ("Price List", "Item Price")
# reports saved with filters: they belong to the company those filters name
SAVED_REPORTS = ("Prepared Report", "Auto Email Report")
# bulk actions: the named documents are checked before anything is queued
BULK_METHODS = {
	"frappe.desk.reportview.delete_items": "items",
	"frappe.desk.doctype.bulk_update.bulk_update.submit_cancel_or_update_docs": "docnames",
	"frappe.model.workflow.bulk_workflow_approval": "docnames",
}


def get_active_company():
	context = ctx_service.current()
	return context and context.company


def extend_bootinfo(bootinfo):
	"""Forms and tree views take their first company from the boot defaults: give them the session's."""
	context = ctx_service.current()
	if context and (company := context.company):
		bootinfo["zohra"] = {"company": company, "revision": context.revision}
		bootinfo["sysdefaults"] = {**bootinfo["sysdefaults"], "company": company}
		defaults = {**bootinfo["user"]["defaults"], "company": company, "Company": company}
		# new buying forms start from this unit's price list, never from another unit's site-wide default
		buying = pricing.unit_price_list(company)
		if not buying and (site := bootinfo["sysdefaults"].get("buying_price_list")) and pricing.usable(site, company):
			buying = site
		for values in (bootinfo["sysdefaults"], defaults):
			values["buying_price_list"] = buying or ""
		bootinfo["user"] = {**bootinfo["user"], "defaults": defaults}


def working_company():
	"""The company operations run in, None where there is no restriction (scripts, jobs without one).

	Refuses a request with no selection, and a company only selected to set it up.
	"""
	context = ctx_service.current()
	if context is None:
		return None
	if context.mode != "work":
		refuse(None, context.company, context)
	return context.company


def require_company(company):
	"""For our own whitelisted methods and reports, which read with queries that no hook filters."""
	working = working_company()
	if working and company != working:
		refuse(None, company, ctx_service.current())


def require_revision(context):
	"""A browser write must come from a screen drawn under the current selection."""
	if not frappe.flags.zohra_company and ctx_service.interactive():
		if ctx_service.header(REVISION_HEADER) != context.revision:
			ctx_service.changed()


def refuse(doctype, company, context):
	if not context.company:
		frappe.throw(_("Choose a company first"), frappe.PermissionError, title=_("No Company"))
	if company == context.company:
		frappe.throw(
			_("{0} is not a ready unit. Only its setup records can be worked on here.").format(company), title=_("Setup Only")
		)
	frappe.throw(
		_("You are working in {0}. This {1} belongs to {2}. Change the company to continue.").format(
			context.company, _(doctype or "record"), company or _("no company")
		),
		title=_("Wrong Company"),
	)


def allowed(doctype, company, context, doc=None):
	if company and company == frappe.flags.zohra_setup_company:
		return True
	if not company:
		# a record still being made gets its company before validate, which asks again
		if doctype == "Bank Account" and doc is not None and not doc.get("is_company_account"):
			return True  # a supplier's or employee's own bank account
		return doctype in SHARED_WHEN_BLANK
	return company == context.company and (context.mode == "work" or doctype in SETUP_DOCTYPES)


@contextmanager
def unit_setup(company):
	"""Lets an administrator write the records of the one company being set up, while working in another.

	The guard and permission check pass that company only. Native permissions still apply.
	Nothing in a request can set it.
	"""
	frappe.only_for("System Manager")
	previous = frappe.flags.zohra_setup_company
	frappe.flags.zohra_setup_company = company
	try:
		yield
	finally:
		frappe.flags.zohra_setup_company = previous


def price_condition(doctype, user=None):
	"""SQL that keeps other companies' buying prices out, "" where nothing is restricted."""
	context = ctx_service.current()
	# a System Manager sees the price lists themselves, to give each one its company. Not their prices.
	if context is None or (doctype == "Price List" and "System Manager" in frappe.get_roles(user)):
		return ""
	condition = pricing.usable_condition(context.company if context.mode == "work" else None)
	if not context.company:
		return "1=0"
	if doctype == "Item Price":
		return f"`tabItem Price`.price_list in (select name from `tabPrice List` where {condition})"
	return condition


def price_visible(doctype, name, price_list):
	context = ctx_service.current()
	if context is None:
		return True
	if doctype == "Price List":
		return "System Manager" in frappe.get_roles() or pricing.usable(name, context.company)
	return pricing.usable(price_list, context.company if context.mode == "work" else None)


def guard_prices(doc, method):
	context = ctx_service.current()
	if context is None or method not in ("onload", "validate", "on_trash", "before_rename"):
		return
	if doc.doctype == "Price List":
		if method == "validate" and "System Manager" not in frappe.get_roles():
			before = doc.get_doc_before_save() or frappe._dict()
			if any((doc.get(f) or 0) != (before.get(f) or 0) for f in ("custom_company", "custom_shared")):
				frappe.throw(_("Only a System Manager can say which company a price list belongs to"), title=_("Wrong Company"))
		return
	stored = None if doc.is_new() else frappe.db.get_value("Item Price", doc.name, "price_list")
	for name in {doc.price_list, stored} - {None}:
		if not price_visible("Item Price", doc.name, name):
			refuse("Item Price", None, context)
	if method != "onload" and context.company:
		require_revision(context)


def query_conditions(user=None, doctype=None):
	"""Lists, link searches and counts. ERPNext's get_all skips this, so our own code must check for itself."""
	if doctype in PRICES:
		return price_condition(doctype, user)
	if doctype in SAVED_REPORTS:
		return reports.saved_condition(doctype)
	field = company_field(doctype)
	parents = [] if field or not doctype or not frappe.get_meta(doctype).istable else owned_parents(doctype)
	if not field and not parents:
		return ""
	context = ctx_service.current()
	if context is None:
		return ""
	# during setup with nothing selected, ERPNext's own lookups may see the company being made
	company = context.company or frappe.flags.zohra_setup_company
	mode = context.mode or "work"
	table = f"`tab{doctype}`"
	if parents:
		owned = ", ".join(frappe.db.escape(p) for p, _field in parents)
		mine = [
			f"({table}.parenttype = {frappe.db.escape(p)} and {table}.parent in"
			f" (select name from `tab{p}` where `{f}` = {frappe.db.escape(company or '')}))"
			for p, f in parents
			if mode == "work" or p in SETUP_DOCTYPES
		]
		return "(" + " or ".join([f"ifnull({table}.parenttype, '') not in ({owned})", *mine]) + ")"
	if not company or (mode != "work" and doctype not in SETUP_DOCTYPES):
		return "1=0"
	column = f"{table}.`{field}`"
	conditions = [f"{column} = {frappe.db.escape(company)}"]
	if doctype in SHARED_WHEN_BLANK:
		conditions.append(f"ifnull({column}, '') = ''")
	elif doctype == "Bank Account":
		conditions.append(f"(ifnull({column}, '') = '' and {table}.is_company_account = 0)")
	return "(" + " or ".join(conditions) + ")"


def has_permission(doc, ptype=None, user=None, debug=False):
	"""Document access by REST, print, files and search. Only ever takes permission away.

	Frappe does not ask this for Administrator; `guard` and `check_request` cover that user.
	"""
	if doc.doctype in PRICES and not doc.is_new():
		return price_visible(doc.doctype, doc.name, doc.get("price_list"))
	if doc.doctype in SAVED_REPORTS and not doc.is_new():
		return reports.saved_visible(doc.name, doc.doctype)
	field = company_field(doc.doctype)
	if not field or (user and user != frappe.session.user):
		return True
	# ERPNext asks to create a mapped document before it has copied the source's company onto it.
	# check_sources has vetted the source, and `guard` checks the company when it is saved.
	if frappe.flags.zohra_mapping and doc.is_new():
		return True
	context = ctx_service.current()
	if context is None:
		return True
	company = doc.get(field)
	if not company and doc.is_new():
		return True
	return allowed(doc.doctype, company, context, doc)


def guard(doc, method=None, *args, **kwargs):
	"""Opening and every write, ignore_permissions included."""
	if doc.doctype in PRICES:
		return guard_prices(doc, method)
	if doc.doctype in SAVED_REPORTS and method == "onload" and not reports.saved_visible(doc.name, doc.doctype):
		refuse("report", None, ctx_service.current())
	field = company_field(doc.doctype)
	if not field:
		if doc.doctype == "Company":
			allow_company_setup(doc, method)
		elif method in ("before_validate", "validate", "on_trash"):
			guard_shared_rows(doc, method)
		return
	if method == "before_validate":
		return
	company = doc.get(field)
	if method in ("validate", "before_update_after_submit"):
		check_integrity(doc, field, company)
	context = ctx_service.current()
	if context is None:
		return
	if not allowed(doc.doctype, company, context, doc):
		refuse(doc.doctype, company, context)
	# these may move between units in scripts, so a session must also own the stored record
	if doc.doctype in HISTORIC_LINKS and not doc.is_new():
		old = frappe.db.get_value(doc.doctype, doc.name, field)
		if not allowed(doc.doctype, old, context, doc):
			refuse(doc.doctype, old, context)
	if method != "onload" and company and company != frappe.flags.zohra_setup_company:
		require_revision(context)


def allow_company_setup(doc, method):
	"""Saving a Company makes ERPNext write its accounts, warehouses and payment rows."""
	if method == "before_validate" and ctx_service.request() and "System Manager" in frappe.get_roles():
		frappe.flags.zohra_setup_company = doc.name or doc.company_name


def check_integrity(doc, field, company):
	"""Holds for every writer, jobs and scripts included."""
	fixed = doc.doctype not in HISTORIC_LINKS and not (frappe.flags.in_patch or frappe.flags.in_migrate)
	if fixed and not doc.is_new():
		before = doc.get_doc_before_save()
		old = before.get(field) if before else frappe.db.get_value(doc.doctype, doc.name, field)
		if old and old != company:
			frappe.throw(_("The company of {0} {1} cannot be changed").format(_(doc.doctype), doc.name), title=_("Wrong Company"))
	if company and (foreign := foreign_link(doc, company)):
		doctype, name, other = foreign
		frappe.throw(
			_("{0} {1} belongs to {2}, but this {3} is for {4}").format(_(doctype), name, other or _("no company"), _(doc.doctype), company),
			title=_("Wrong Company"),
		)


def guard_shared_rows(doc, method):
	"""A shared master (Item, Supplier, Mode of Payment ...) keeps each company's rows to that company.

	A new document is checked before ERPNext adds its own default rows (before_validate), a saved
	one is compared with what is stored (validate), and deleting looks at what would go (on_trash).
	"""
	meta = doc.meta
	if meta.istable or meta.issingle or meta.is_virtual or doc.doctype in NOT_SEPARATED:
		return
	if frappe.flags.in_patch or frappe.flags.in_migrate or frappe.flags.in_install:
		return
	if method == "before_validate" and not doc.is_new():
		return
	context = ctx_service.current()
	mine = {context and context.company, frappe.flags.zohra_setup_company} - {None}

	def settings(source):
		"""[(table label, companies, row values)] of the rows that belong to some company."""
		out = []
		for df, rows in company_rows(source):
			values = [f for f in frappe.get_meta(df.options).fields if f.fieldtype not in frappe.model.no_value_fields]
			for row, named, linked in rows:
				if method == "validate" and named and linked - {named}:
					frappe.throw(
						_("Row {0} of {1}: the records chosen do not belong to {2}").format(row.idx, _(df.label), named),
						title=_("Wrong Company"),
					)
				if owners := ({named} - {None, ""}) | linked:
					out.append((df.label, sorted(owners), repr([cast(f.fieldtype, row.get(f.fieldname)) for f in values])))
		return sorted(out)

	now = settings(doc)
	if method == "validate" and doc.is_new():
		return
	if context is None:
		return
	if method == "on_trash":
		before, now = now, []
	else:
		saved = doc.get_doc_before_save()
		before = settings(saved) if saved else []
	others = lambda rows: [r for r in rows if not set(r[1]) <= mine]  # noqa: E731
	if others(before) != others(now):
		label = (others(before) or others(now))[0][0]
		frappe.throw(
			_("{0} holds settings of other companies. Only the rows of {1} can be changed.").format(_(label), context.company or "-"),
			title=_("Wrong Company"),
		)
	if before != now and context.company and context.company != frappe.flags.zohra_setup_company:
		require_revision(context)


def refuse_column(field):
	frappe.throw(
		_("Items cannot be sorted or filtered by {0}: it is one figure for all companies. Use the purchase history of this company.").format(
			_(frappe.get_meta("Item").get_label(field))
		),
		title=_("Not Available"),
	)


def api_method():
	"""The whitelisted method this request calls, or None."""
	path = frappe.local.request.path
	for prefix in ("/api/method/", "/api/v1/method/", "/api/v2/method/"):
		if path.startswith(prefix):
			return path[len(prefix) :].strip("/")
	return frappe.form_dict.get("cmd")


def named_documents(method):
	"""(doctype, [names]) this request asks for directly, or (None, [])."""
	form = frappe.form_dict
	parts = [unquote(p) for p in frappe.local.request.path.strip("/").split("/")]
	for prefix in (["api", "resource"], ["api", "v1", "resource"], ["api", "v2", "document"]):
		if parts[: len(prefix)] == prefix and len(parts) > len(prefix) + 1:
			return parts[len(prefix)], [parts[len(prefix) + 1]]
	if method == "run_doc_method":
		sent = form_doc()
		if sent and sent.get("name"):
			return sent.doctype, [sent.name]
		return form.get("dt"), [form.get("dn")] if form.get("dn") else []
	if method in BULK_METHODS:
		return form.get("doctype"), frappe.parse_json(form.get(BULK_METHODS[method]) or "[]")
	if method in NAMED_DOCUMENT_METHODS or parts == ["printview"]:
		doctype = form.get("doctype") or form.get("doc")
		if form.get("name") and isinstance(doctype, str):
			return doctype, [form.get("name")]
	return None, []


def form_doc():
	docs = frappe.form_dict.get("docs")
	return frappe._dict(frappe.parse_json(docs)) if docs else None


def written_doctype(method):
	"""The DocType a save or bulk request writes."""
	if method == "frappe.desk.form.save.savedocs":
		return frappe.parse_json(frappe.form_dict.get("doc") or "{}").get("doctype")
	if method in SAVE_METHODS or method in BULK_METHODS:
		return frappe.form_dict.get("doctype")


def check_request():
	"""auth_hooks: runs after the user is known, whether by session or token, and before the request does anything."""
	if not ctx_service.request():
		return
	method = api_method()
	if method in OPEN_METHODS or frappe.session.user == "Guest":
		return
	company, revision = ctx_service.header(), ctx_service.header(REVISION_HEADER)
	# the headers only say what the tab believes. A tab that believes wrong is stopped here.
	if ctx_service.interactive():
		if company or revision:
			value = ctx_service.stored() or {}
			if (company and company != value.get("company")) or (revision and revision != value.get("revision")):
				ctx_service.changed()
	elif company and ctx_service.allowed_mode(company) != "work":
		frappe.throw(_("This company cannot be worked in"), frappe.PermissionError)

	if method == "run_doc_method" and form_doc():
		# the document method works on what the browser sent, so that company is checked as well
		sent = form_doc()
		if field := company_field(sent.get("doctype")):
			context = ctx_service.current()
			if not allowed(sent.get("doctype"), sent.get(field), context, sent):
				refuse(sent.get("doctype"), sent.get(field), context)

	if context := ctx_service.current():
		surfaces.check_sources(method, context, refuse)
		surfaces.check_method(method, context, refuse)
		surfaces.mark_item_rates(method, refuse_column)
		surfaces.limit_rows(method, context, refuse)
		surfaces.keep_hidden_rows(method, context)

	written = written_doctype(method)
	if method == IMPORT_START or (written and company_field(written)):
		require_revision(ctx_service.current())

	doctype, names = named_documents(method)
	if names and doctype in PRICES:
		for name in names:
			if not price_visible(doctype, name, doctype == "Item Price" and frappe.db.get_value(doctype, name, "price_list")):
				refuse(doctype, None, ctx_service.current())
	field = names and doctype and frappe.db.exists("DocType", doctype, cache=True) and company_field(doctype)
	if field:
		context = ctx_service.current()
		for row in frappe.get_all(doctype, filters={"name": ["in", names]}, fields=["*"]):
			if not allowed(doctype, row.get(field), context, row):
				refuse(doctype, row.get(field), context)

	if context := ctx_service.current():
		if doctype == "Prepared Report":
			for name in names:
				reports.check_prepared(name, context, refuse)
		elif doctype == "Auto Email Report":
			for name in names:
				if not reports.saved_visible(name, doctype):
					refuse("report", None, context)
		reports.check_request(method, context, refuse)


def vary_on_company(response, request=None):
	# link searches are cached by the browser; one selection must not be served another's result
	if response is not None:
		response.headers.add("Vary", f"{HEADER}, {REVISION_HEADER}")
