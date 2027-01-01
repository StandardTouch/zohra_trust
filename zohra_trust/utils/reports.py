"""Reports while working in a company (spec 11, Phase 3B). See REPORT_COVERAGE.md.

Reports read the database directly, so no permission hook narrows their rows. Only reports that have been
read and tested run here, with the company fixed to the selected one. Every other report is refused.
"""

from urllib.parse import unquote

import frappe
from frappe import _
from frappe.utils import cint, sbool

from zohra_trust.utils import company_context as ctx_service
from zohra_trust.utils import surfaces
from zohra_trust.utils.units import eligible_units, is_eligible

# each is covered by tests/test_company_reports.py
SAFE_REPORTS = frozenset(
	{
		# accounting
		"General Ledger", "Trial Balance", "Trial Balance for Party", "Balance Sheet", "Profit and Loss Statement",
		"Cash Flow", "Bank Reconciliation Statement", "Bank Clearance Summary", "Account Balance", "Financial Ratios",
		"Budget Variance Report", "General and Payment Ledger Comparison", "Receipts and Payments Account",
		"Day Book", "Payment Ledger",
		# payables, receivables, purchasing
		"Accounts Payable", "Accounts Payable Summary", "Accounts Receivable", "Accounts Receivable Summary",
		"Supplier Ledger Summary", "Customer Ledger Summary", "Purchase Register", "Item-wise Purchase Register",
		"Purchase Order Analysis", "Requested Items to Order and Receive", "Purchase Analytics",
		"Purchase Order Trends", "Purchase Receipt Trends", "Purchase Invoice Trends", "Received Items To Be Billed",
		"Supplier Quotation Comparison", "Procurement Tracker", "Payment Period Based On Invoice Date",
		"Item-wise Purchase History", "Billed Items To Be Received",
		# stock
		"Stock Ledger", "Stock Balance", "Stock Projected Qty", "Stock Ageing", "Stock Analytics",
		"Warehouse Wise Stock Balance", "Total Stock Summary", "Warehouse wise Item Balance Age and Value",
		"Batch-Wise Balance History", "Item Shortage Report",
	}
)  # fmt: skip
# why a report is refused, where there is something better to say than "not checked"
REASONS = {
	"Stock and Account Value Comparison": "It needs perpetual inventory, which the trust keeps off.",
	"Item Prices": "It mixes every company's purchase rates. Use the Item Price list.",
	"Consolidated Financial Statement": "Consolidated figures are not available yet. Run the statement in each company.",
	"Itemwise Recommended Reorder Level": "It adds up every company's consumption. Use Stock Projected Qty.",
	"Stock Qty vs Batch Qty": "It compares batches of every company. Use Batch-Wise Balance History.",
	"Serial No Ledger": "It has no company filter. Use Stock Ledger.",
	"Item Wise Consumption": "It has no company filter and adds up every company. Use Stock Ledger, or the Out Qty of Stock Balance.",
}
RUNS = (
	"frappe.desk.query_report.run",
	"frappe.desk.query_report.export_query",
	"frappe.core.doctype.prepared_report.prepared_report.make_prepared_report",
)
EMAILED = (
	"frappe.email.doctype.auto_email_report.auto_email_report.download",
	"frappe.email.doctype.auto_email_report.auto_email_report.send_now",
)
SAVED_OUTPUT = {
	"frappe.core.doctype.prepared_report.prepared_report.download_attachment": "dn",
	"frappe.core.doctype.prepared_report.prepared_report.enqueue_json_to_csv_conversion": "prepared_report_name",
}


def check_request(method, context, refuse):
	"""Called for every request with a selection, before it does anything."""
	form = frappe.form_dict
	if method in RUNS:
		if method == RUNS[1] and cint(form.get("export_in_background")):
			# Frappe attaches that file to the Report, where nothing records its company
			frappe.throw(_("Export in background is not available while working in a company. Export directly."), title=_("Not Available"))
		filters = check(form.get("report_name"), frappe.parse_json(form.get("filters") or "{}") or {}, context, refuse)
		saved = saved_filters(form.get("report_name")) if method == RUNS[0] and sbool(form.get("are_default_filters", True)) else None
		if saved:
			# Frappe swaps these in after this check and runs them as stored, so they must pass it as they are
			if not isinstance(saved, dict) or not saved.get("company"):
				refuse("report", None, context)
			check(form.get("report_name"), saved, context, refuse)
		for name in (filters.get("prepared_report_name"), form.get("prepared_report_name"), (saved or {}).get("prepared_report_name")):
			if name:
				check_prepared(name, context, refuse)
		form["filters"] = frappe.as_json(filters)
	elif method in EMAILED:
		saved = frappe.get_doc("Auto Email Report", form.get("name"))
		filters = frappe.parse_json(saved.filters or "{}") or {}
		# the stored filters run as they are, so they must already name this company
		if not filters.get("company"):
			refuse("report", None, context)
		check(saved.report, filters, context, refuse)
	elif method in SAVED_OUTPUT:
		check_prepared(form.get(SAVED_OUTPUT[method]), context, refuse)
	elif frappe.local.request.path.startswith("/private/files/"):
		check_file(unquote(frappe.local.request.path), context, refuse)


def saved_filters(report_name):
	"""What a saved custom report runs instead of the request's filters."""
	report = frappe.db.get_value("Report", report_name, ["report_type", "json"], as_dict=True)
	if report and report.report_type == "Custom Report":
		return (frappe.parse_json(report.json or "{}") or {}).get("filters")


def check(report_name, filters, context, refuse):
	"""The filters this report may run with. Refuses the report, or a filter that names another company."""
	if context.mode != "work":
		refuse(None, context.company, context)
	report = frappe.db.get_value("Report", report_name, ["report_type", "reference_report"], as_dict=True)
	# only a saved view of a report runs that report's code; a Query Report naming one still runs its own SQL
	base = report.reference_report if report and report.report_type == "Custom Report" and report.reference_report else report_name
	if base not in SAFE_REPORTS:
		reason = _(REASONS[base]) if base in REASONS else _("It has not been checked for company separation.")
		frappe.throw(_("{0} is not available while working in a company. {1}").format(_(report_name), reason), title=_("Not Available"))

	chosen = filters.get("company")
	for other in chosen if isinstance(chosen, list) else [chosen]:
		if other and other != context.company:
			refuse("report", other, context)
	companies, names = set(), set()
	surfaces.asked(filters, companies, names)
	for company in companies - {context.company}:
		refuse("report", company, context)
	surfaces.refuse_names(names, context, refuse)
	return {**filters, "company": [context.company] if isinstance(chosen, list) else context.company}


def company_of(name, doctype="Prepared Report"):
	"""The one company the saved filters of a finished or scheduled report name, else None."""
	return filter_company(frappe.db.get_value(doctype, name, "filters"))


def filter_company(filters):
	try:
		filters = frappe.parse_json(filters or "{}")
	except ValueError:
		return None
	company = filters.get("company") if isinstance(filters, dict) else None
	return company if isinstance(company, str) else None


def check_prepared(name, context, refuse):
	"""A finished report holds rows: it belongs to the company it was run for."""
	company = company_of(name)
	if context.mode != "work" or company != context.company:
		refuse("report", company if isinstance(company, str) else None, context)


def check_file(url, context, refuse):
	filters = {"file_url": url, "attached_to_doctype": "Prepared Report"}
	# identical content is stored once, so reports of several companies can share one URL: the same bytes
	names = frappe.get_all("File", filters=filters, pluck="attached_to_name")
	if names and not any(company_of(name) == context.company for name in names):
		check_prepared(names[0], context, refuse)


def saved_condition(doctype):
	"""SQL that lists only this company's finished or scheduled reports, "" where nothing is restricted."""
	context = ctx_service.current()
	if context is None:
		return ""
	if context.mode != "work" or not context.company:
		return "1=0"
	column = f"`tab{doctype}`.filters"
	# json_valid first: one unreadable row must not break the whole list
	return f"if(json_valid({column}), json_unquote(json_extract({column}, '$.company')), null) = {frappe.db.escape(context.company)}"


def saved_visible(name, doctype="Prepared Report"):
	context = ctx_service.current()
	return context is None or (context.mode == "work" and company_of(name, doctype) == context.company)


def email_company(doc):
	"""The company an Auto Email Report runs in, None on a site with no unit. Refuses anything unclear.

	The scheduler has no session, so the saved filters must name one unit and the report's user must be
	allowed to work in it.
	"""
	if not eligible_units():
		return None
	company = filter_company(doc.filters)
	if not company or not is_eligible(company):
		frappe.throw(_("The filters of this emailed report must name one company that can be worked in"), title=_("Wrong Company"))
	if not frappe.db.get_value("User", doc.user, "enabled") or not ctx_service.permitted(company, doc.user):
		frappe.throw(_("{0} may not work in {1}").format(doc.user, company), title=_("Wrong Company"))
	filters = frappe.parse_json(doc.filters)
	check(doc.report, filters, ctx_service.Context(company, "work"), _refuse)
	return company


def check_email(doc, method=None):
	"""validate and on_trash: a session changes only its own company's emailed reports."""
	context = ctx_service.current()
	if context:
		stored = None if doc.is_new() else company_of(doc.name, doc.doctype)
		named = [filter_company(doc.filters)] + ([] if doc.is_new() else [stored])
		for company in named:
			if context.mode != "work" or company != context.company:
				_refuse("report", company, context)
		from zohra_trust.utils.active_company import require_revision  # imports this module

		require_revision(context)
	if method != "on_trash":
		email_company(doc)


def _refuse(doctype, company, context):
	from zohra_trust.utils.active_company import refuse  # imports this module

	refuse(doctype, company, context)


class ScopedEmailReport:
	"""extend_doctype_class of Auto Email Report: send, download and the scheduler all build content here."""

	def get_report_content(self):
		company = email_company(self)
		if not company:
			return super().get_report_content()
		previous = frappe.session.user
		# a job has no browser: it runs as the report's user. A click keeps its own session.
		switch = not ctx_service.request() and previous != self.user
		if switch:
			frappe.set_user(self.user)
		try:
			with ctx_service.company_context(company):
				return super().get_report_content()
		finally:
			if switch:
				frappe.set_user(previous)

	def send(self):
		try:
			email_company(self)
		except (frappe.ValidationError, frappe.PermissionError):
			if ctx_service.request():
				raise
			# one refused report must not stop the scheduler's other reports
			self.log_error(f"Auto Email Report {self.name} was not sent")
			return
		return super().send()
