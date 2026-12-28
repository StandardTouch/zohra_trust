"""Home page: what is still to be done in the company chosen in this browser."""

import frappe
from frappe import _
from frappe.utils import add_months, getdate, today

from zohra_trust.utils import company_context
from zohra_trust.utils.dates import month_bounds

# doctype: what its drafts are called on the home page
DRAFTS = {
	"Purchase Invoice": "Purchase bills",
	"Material Consumption": "Material consumption entries",
	"Cash Bank Voucher": "Cash and bank vouchers",
	"Boarding Attendance": "Attendance sheets",
	"Food Expenditure Statement": "Food statements",
	"Result Sheet of Inmates": "Result sheets",
}


def names(doctype, company, **filters):
	return frappe.get_list(doctype, filters={"company": company, **filters}, pluck="name", limit_page_length=0)


def can(doctype, ptype="read"):
	return frappe.has_permission(doctype, ptype)


@frappe.whitelist()
def pending_work():
	"""Lines of {label, doctype} plus one of: names (open it or list them) or values (start a new one)."""
	context = company_context.current()
	company = context and context.mode == "work" and context.company
	if not company:
		return []
	lines = []

	def add(label, doctype, **target):
		lines.append({"label": label, "doctype": doctype, **target})

	# a unit that has not started using the system gets no reminders
	has_bills = frappe.db.exists("Purchase Invoice", {"company": company, "docstatus": 1})
	has_students = frappe.db.exists("Student Enrollment", {"unit": company, "status": "Enrolled"})

	if has_bills and can("Material Consumption", "create") and not names("Material Consumption", company, posting_date=today(), docstatus=["<", 2]):
		add(_("Enter today's material consumption"), "Material Consumption", values={})

	last = add_months(getdate(today()), -1)
	month, year = last.strftime("%B"), last.year
	end = month_bounds(month, year)[1]
	for needed, doctype, label in (
		(has_students, "Boarding Attendance", _("Enter attendance of {0} {1}")),
		(has_bills, "Food Expenditure Statement", _("Make the food statement of {0} {1}")),
	):
		if needed and can(doctype, "create") and not names(doctype, company, period_end=end, docstatus=["<", 2]):
			add(label.format(_(month), year), doctype, values={"month": month, "year": year})

	for doctype, what in DRAFTS.items():
		drafts = names(doctype, company, docstatus=0) if can(doctype) else []
		if drafts:
			add(_("{0} not submitted: {1}").format(_(what), len(drafts)), doctype, names=drafts)

	if can("Purchase Invoice") and can("Payment Entry", "create"):
		unpaid = names("Purchase Invoice", company, docstatus=1, is_return=0, outstanding_amount=[">", 0])
		if unpaid:
			add(_("Purchase bills still to pay: {0}").format(len(unpaid)), "Purchase Invoice", names=unpaid)

	if can("Result Sheet of Inmates", "submit"):
		finals = frappe.get_all("Trust Exam", filters={"is_final": 1}, pluck="name")
		sheets = names("Result Sheet of Inmates", company, docstatus=1, promotion_done=0, exam=["in", finals])
		if sheets:
			add(_("Promote the girls from the Final result sheet"), "Result Sheet of Inmates", names=sheets)
	return lines
