import frappe
from frappe.tests.utils import FrappeTestCase

from zohra_trust.tests.helpers import make_unit, purchase

COMPANY, ABBR = "Test Hostel YC", "TYC"


class TestYearClosing(FrappeTestCase):
	def test_closing_voucher_does_not_change_march_statement(self):
		make_unit(COMPANY, ABBR)
		purchase(ABBR, COMPANY, "2026-06-03", {"Vegetables": (1, 500)}, stock=False)
		purchase(ABBR, COMPANY, "2027-03-03", {"Vegetables": (1, 300)}, stock=False)
		closing = frappe.get_doc(
			{
				"doctype": "Period Closing Voucher",
				"company": COMPANY,
				"fiscal_year": "2026-2027",
				"period_start_date": "2026-04-01",
				"period_end_date": "2027-03-31",
				"transaction_date": "2027-03-31",
				"closing_account_head": frappe.db.get_value("Account", {"company": COMPANY, "root_type": ["in", ["Equity", "Liability"]], "is_group": 0, "account_type": ""}),
				"remarks": "test",
			}
		)
		closing.insert()
		closing.submit()
		self.assertTrue(frappe.db.exists("GL Entry", {"voucher_no": closing.name, "account": f"Vegetables - {ABBR}"}))

		statement = frappe.get_doc({"doctype": "Food Expenditure Statement", "company": COMPANY, "month": "March", "year": 2027, "is_opening": 1})
		statement.fill()
		head = next(l for l in statement.lines if l.account == f"Vegetables - {ABBR}")
		self.assertEqual(head.expenditure_amount, 300)
