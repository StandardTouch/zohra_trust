import frappe
from frappe.desk.search import search_link
from frappe.tests.utils import FrappeTestCase

from zohra_trust.setup.create_unit import BANK_MODES, create_company, create_unit
from zohra_trust.utils.active_company import HEADER, SPECIAL_FIELDS, company_field, get_active_company, guard_report

A, B = "Mode Test A", "Mode Test B"


class TestCompanyMode(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		create_company(A, "MTA")
		create_company(B, "MTB")

	def tearDown(self):
		frappe.local.request = None

	def test_unit_setup_links_bank_payment_modes(self):
		create_unit("Mode Test C", "MTC", sanctioned_strength=150, grant_rate=850, effective_from="2026-04-01")
		for mode in BANK_MODES:
			account = frappe.db.get_value("Mode of Payment Account", {"parent": mode, "company": "Mode Test C"}, "default_account")
			self.assertEqual(account, "Bank - MTC", mode)

	def open_tab(self, company):
		frappe.local.request = frappe._dict(headers={HEADER: company.replace(" ", "%20")}, method="POST", path="/")

	def warehouse_companies(self):
		return set(frappe.get_list("Warehouse", pluck="company", limit_page_length=0))

	def test_list_shows_only_the_active_company(self):
		for company in (A, B):
			self.open_tab(company)
			self.assertEqual(self.warehouse_companies(), {company})

	def test_link_search_shows_only_the_active_company(self):
		self.open_tab(A)
		names = [row["value"] for row in search_link("Warehouse", "Stores")]
		self.assertEqual(names, ["Stores - MTA"])

	def test_every_company_doctype_lists_only_the_active_company(self):
		self.open_tab(A)
		with_company = frappe.get_all("DocField", filters={"fieldname": "company", "options": "Company"}, pluck="parent")
		checked = 0
		for doctype in sorted({*with_company, *SPECIAL_FIELDS}):
			field = company_field(doctype)
			if not field or not frappe.db.table_exists(doctype):
				continue
			found = set(frappe.get_list(doctype, pluck=field, limit_page_length=0)) - {None, ""}
			self.assertTrue(found <= {A}, f"{doctype}: {found}")
			checked += 1
		self.assertGreater(checked, 30)

	def test_a_record_of_another_company_cannot_be_opened_or_changed(self):
		other = frappe.get_doc("Warehouse", "Stores - MTB")
		self.open_tab(A)
		for action in (lambda: other.run_method("onload"), other.save, lambda: frappe.delete_doc("Warehouse", other.name)):
			self.assertRaisesRegex(frappe.ValidationError, "You are working in", action)
		self.open_tab(B)
		other.reload()
		other.save()

	def test_a_report_of_another_company_is_refused(self):
		self.open_tab(A)
		frappe.local.request.path = "/api/method/frappe.desk.query_report.run"
		for company, refused in ((B, True), (A, False)):
			frappe.local.form_dict = frappe._dict(filters=frappe.as_json({"company": company}))
			if refused:
				self.assertRaisesRegex(frappe.ValidationError, "You are working in", guard_report)
			else:
				guard_report()

	def test_nothing_changes_without_the_header(self):
		self.assertTrue({A, B} <= self.warehouse_companies())

	def test_unknown_company_is_ignored(self):
		self.open_tab("No Such Company")
		self.assertIsNone(get_active_company())
