"""Home page pending-work list."""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_months, getdate, today

from zohra_trust.api.pending_work import pending_work
from zohra_trust.tests.helpers import make_attendance, make_student, make_unit

COMPANY, OTHER = "Pending Test A", "Pending Test B"


class TestPendingWork(FrappeTestCase):
	def lines(self, company):
		frappe.local.request = frappe._dict(headers={"X-Zohra-Company": company}, method="GET")
		try:
			return {(line["doctype"], "names" if "names" in line else "new"): line for line in pending_work()}
		finally:
			del frappe.local.request

	def test_lines_follow_the_records_of_the_chosen_company(self):
		make_unit(COMPANY, "PTA")
		make_unit(OTHER, "PTB")
		make_student(COMPANY, 1, enrollment_date="2026-04-01")
		last = add_months(getdate(today()), -1)
		missing = ("Boarding Attendance", "new")
		draft = ("Boarding Attendance", "names")

		self.assertIn(missing, self.lines(COMPANY))
		# no purchase yet, so nothing to consume; the other unit has not started at all
		self.assertNotIn(("Material Consumption", "new"), self.lines(COMPANY))
		self.assertEqual(self.lines(OTHER), {})

		doc = make_attendance(COMPANY, last.strftime("%B"), year=last.year)
		doc.fill_rows()
		doc.insert()
		self.assertNotIn(missing, self.lines(COMPANY))
		self.assertEqual(self.lines(COMPANY)[draft]["names"], [doc.name])
		self.assertNotIn(draft, self.lines(OTHER))

	def test_nothing_without_a_chosen_company(self):
		self.assertEqual(pending_work(), [])
