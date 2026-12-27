"""Company mode (spec 11): the company a browser tab is working in, the list filter and the guard."""

from contextlib import contextmanager
from urllib.parse import unquote

import frappe
from frappe import _

HEADER = "X-Zohra-Company"

# DocTypes whose company is held in another field. Every other DocType uses its own `company` link.
SPECIAL_FIELDS = {"Student Enrollment": "unit", "Trust Student": "home_unit"}
# Company itself feeds the picker; Trust School.company is not about ownership (spec 11.2)
NOT_SEPARATED = ("Company", "Trust School")
REPORT_METHODS = ("frappe.desk.query_report.run", "frappe.desk.query_report.export_query")


def company_field(doctype):
	"""The field that says which company a record belongs to, or None when the DocType is shared."""
	if doctype in NOT_SEPARATED:
		return None
	if doctype in SPECIAL_FIELDS:
		return SPECIAL_FIELDS[doctype]
	meta = frappe.get_meta(doctype)
	if meta.istable or meta.issingle or meta.is_virtual:
		return None
	field = meta.get_field("company")
	return "company" if field and field.fieldtype == "Link" and field.options == "Company" else None


def get_active_company():
	"""The company sent by the tab, or None (jobs, scripts, tests, API clients)."""
	headers = getattr(getattr(frappe.local, "request", None), "headers", None)
	company = unquote((headers and headers.get(HEADER)) or "")
	if company and frappe.db.get_value("Company", company, "is_group") == 0:
		return company
	return None


@contextmanager
def unit_setup(company):
	"""Lets an administrator write the records of the one company being set up, while working in another.

	Only the guard looks at this, and only for that company: lists, reports and every other company
	stay as they are. Native permissions still apply. Nothing in a request can set it.
	"""
	frappe.only_for("System Manager")
	previous = frappe.flags.zohra_setup_company
	frappe.flags.zohra_setup_company = company
	try:
		yield
	finally:
		frappe.flags.zohra_setup_company = previous


def query_conditions(user=None, doctype=None):
	company = get_active_company()
	field = company and doctype and company_field(doctype)
	if not field:
		return ""
	column = f"`tab{doctype}`.`{field}`"
	# records that name no company are shared by all
	return f"(ifnull({column}, '') = '' or {column} = {frappe.db.escape(company)})"


def guard(doc, method=None):
	"""Refuse to open or change a record of another company."""
	company = get_active_company()
	# documents the system makes on its own (ignore_permissions) follow the record that made them
	if not company or doc.flags.ignore_permissions:
		return
	field = company_field(doc.doctype)
	other = field and doc.get(field)
	if other and other not in (company, frappe.flags.zohra_setup_company):
		frappe.throw(
			_("You are working in {0}. This {1} belongs to {2}. Change the company to continue.").format(
				company, _(doc.doctype), other
			),
			title=_("Wrong Company"),
		)


def guard_report():
	"""Reports read the database directly, so their company filter is checked before they run."""
	company = get_active_company()
	if not company or not frappe.request.path.endswith(REPORT_METHODS):
		return
	filters = frappe.parse_json(frappe.form_dict.get("filters") or {}) or {}
	chosen = filters.get("company") or []
	for other in chosen if isinstance(chosen, list) else [chosen]:
		if other != company:
			frappe.throw(_("You are working in {0}. Change the company to see {1}.").format(company, other), title=_("Wrong Company"))


def vary_on_company(response, request=None):
	# link searches are cached by the browser; one company must not be served another's result
	if response is not None:
		response.headers.add("Vary", HEADER)
