"""Company mode inside one process: ownership policy, links, shared masters, generated records and jobs."""

import frappe
from frappe.desk.search import search_link
from frappe.tests.utils import FrappeTestCase

from zohra_trust.api.pending_work import pending_work
from zohra_trust.setup.create_unit import BANK_MODES, create_company, create_unit
from zohra_trust.tests.helpers import login_session, make_student, make_unit, seed_stock
from zohra_trust.utils import reports
from zohra_trust.utils.active_company import get_active_company, guard, refuse, require_company
from zohra_trust.utils.company_context import (
	CompanyChanged,
	_key,
	allowed_mode,
	company_context,
	current,
	run_for_company,
	setup_companies,
	stored,
)
from zohra_trust.utils.ownership import SHARED_WHEN_BLANK, SPECIAL_FIELDS, company_field, foreign_link

A, B = "Mode Test A", "Mode Test B"


def ledger(company, abbr):
	parent = frappe.db.get_value("Account", {"company": company, "account_type": "Bank", "is_group": 1}, "name")
	name = f"Mode Bank {frappe.generate_hash(length=4)}"
	return frappe.get_doc(
		{"doctype": "Account", "account_name": name, "company": company, "account_type": "Bank", "parent_account": parent}
	).insert().name


def bank_account(company, abbr):
	bank = frappe.db.get_value("Bank", "Mode Test Bank") or frappe.get_doc({"doctype": "Bank", "bank_name": "Mode Test Bank"}).insert().name
	return frappe.get_doc(
		{"doctype": "Bank Account", "account_name": f"Mode {abbr} {frappe.generate_hash(length=4)}", "bank": bank, "company": company,
		 "is_company_account": 1, "account": ledger(company, abbr)}
	).insert()


def journal(company, debit, credit):
	return frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"company": company,
			"posting_date": "2026-05-01",
			"accounts": [
				{"account": debit, "debit_in_account_currency": 10},
				{"account": credit, "credit_in_account_currency": 10},
			],
		}
	)


def run_report(filters=None):
	"""What the request check does to a General Ledger request."""
	frappe.local.form_dict = frappe._dict(report_name="General Ledger", filters=frappe.as_json(filters or {}))
	reports.check_request("frappe.desk.query_report.run", current(), refuse)


class TestCompanyMode(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		for company, abbr in ((A, "MTA"), (B, "MTB")):
			create_company(company, abbr)
			if not frappe.db.exists("Trust Unit Profile", company):
				frappe.get_doc({"doctype": "Trust Unit Profile", "company": company, "unit_type": "School"}).insert()

	def warehouse_companies(self):
		return set(frappe.get_list("Warehouse", pluck="company", limit_page_length=0))

	def test_unit_setup_links_bank_payment_modes(self):
		create_unit("Mode Test C", "MTC", sanctioned_strength=150, grant_rate=850, effective_from="2026-04-01")
		for mode in BANK_MODES:
			account = frappe.db.get_value("Mode of Payment Account", {"parent": mode, "company": "Mode Test C"}, "default_account")
			self.assertEqual(account, "Bank - MTC", mode)

	def test_nothing_is_visible_before_a_company_is_chosen(self):
		with login_session():
			self.assertEqual(self.warehouse_companies(), set())
			self.assertEqual(frappe.get_list("Account"), [])
			self.assertRaisesRegex(frappe.PermissionError, "Choose a company", frappe.get_doc("Warehouse", "Stores - MTA").save)
		# a script or migration is not a browser and is not limited
		self.assertTrue({A, B} <= self.warehouse_companies())

	def test_lists_and_link_search_follow_the_session(self):
		for company, abbr in ((A, "MTA"), (B, "MTB")):
			with login_session(company):
				self.assertEqual(self.warehouse_companies(), {company})
				self.assertEqual([r["value"] for r in search_link("Warehouse", "Stores")], [f"Stores - {abbr}"])
				children = frappe.get_list("Mode of Payment Account", parent_doctype="Mode of Payment", pluck="name")
				self.assertTrue(isinstance(children, list))

	def test_every_owned_doctype_lists_only_the_active_company(self):
		with_company = frappe.get_all("DocField", filters={"fieldname": "company", "options": "Company"}, pluck="parent")
		checked = 0
		with login_session(A):
			for doctype in sorted({*with_company, *SPECIAL_FIELDS}):
				field = company_field(doctype)
				if not field or not frappe.db.table_exists(doctype):
					continue
				found = set(frappe.get_list(doctype, pluck=field, limit_page_length=0)) - {None, ""}
				self.assertTrue(found <= {A}, f"{doctype}: {found}")
				checked += 1
		self.assertGreater(checked, 30)

	def test_zt08_students_and_enrollments_follow_home_unit_and_unit(self):
		for unit, abbr in (("Mode Test F", "MTF"), ("Mode Test G", "MTG")):
			make_unit(unit, abbr)
			make_student(unit, 1)
		with login_session("Mode Test F"):
			self.assertEqual(set(frappe.get_list("Trust Student", pluck="home_unit")), {"Mode Test F"})
			self.assertEqual(set(frappe.get_list("Student Enrollment", pluck="unit")), {"Mode Test F"})

	def test_a_record_without_an_owner_is_not_shared(self):
		frappe.db.set_value("Warehouse", "Stores - MTB", "company", "")
		try:
			with login_session(A):
				self.assertNotIn("Stores - MTB", frappe.get_list("Warehouse", pluck="name", limit_page_length=0))
				self.assertRaisesRegex(frappe.ValidationError, "no company", frappe.get_doc("Warehouse", "Stores - MTB").run_method, "onload")
		finally:
			frappe.db.set_value("Warehouse", "Stores - MTB", "company", B)

	def test_another_companys_record_cannot_be_opened_changed_or_claimed(self):
		other = frappe.get_doc("Warehouse", "Stores - MTB")
		with login_session(A):
			for action in (lambda: other.run_method("onload"), lambda: frappe.delete_doc("Warehouse", other.name), other.save):
				self.assertRaisesRegex(frappe.ValidationError, "You are working in", action)
			other.reload()
			other.company = A  # ERPNext's own tree check speaks first for a warehouse
			self.assertRaises(frappe.ValidationError, other.save)
		self.assertEqual(frappe.db.get_value("Warehouse", other.name, "company"), B)

	def test_the_owner_of_a_saved_record_cannot_change(self):
		account, mine = bank_account(B, "MTB"), ledger(A, "MTA")

		def claimed(**flags):
			account.reload()
			account.company, account.account = A, mine
			account.flags.update(flags)
			self.assertRaisesRegex(frappe.ValidationError, "cannot be changed", account.save)

		for scope in (lambda: company_context(A), lambda: login_session(A)):
			with scope():
				claimed()
		claimed(ignore_permissions=True)

	def test_linked_records_must_be_the_documents_company(self):
		wrong = journal(A, "Cash - MTA", "Cash - MTB")
		for scope in (lambda: company_context(A), lambda: login_session(A)):
			with scope():
				self.assertRaisesRegex(frappe.ValidationError, "belongs? to", wrong.insert)
		# scripts and jobs without a context are held to the same rule
		self.assertRaisesRegex(frappe.ValidationError, "belongs? to", journal(A, "Cash - MTA", "Cash - MTB").insert)
		# ERPNext does not check this link itself
		supplier_group = frappe.db.get_value("Supplier Group", {"is_group": 0}, "name")
		supplier = frappe.get_doc(
			{"doctype": "Supplier", "supplier_name": "Mode Test Supplier", "supplier_group": supplier_group}
		).insert()
		account = bank_account(B, "MTB")
		payment = frappe.get_doc({"doctype": "Payment Entry", "company": A, "party_type": "Supplier", "party": supplier.name})
		payment.bank_account = account.name
		self.assertEqual(foreign_link(payment, A)[:2], ("Bank Account", account.name))

	def test_generated_and_reversing_entries_stay_in_the_company(self):
		with company_context(A):
			account = frappe.db.get_value("Account", {"company": A, "root_type": "Expense", "is_group": 0}, "name")
			entry = journal(A, account, "Cash - MTA")
			entry.accounts[0].cost_center = frappe.db.get_value("Company", A, "cost_center")
			entry.insert()
			entry.submit()
			entry.cancel()
		owners = frappe.get_all("GL Entry", filters={"voucher_no": entry.name}, pluck="company")
		self.assertTrue(owners)
		self.assertEqual(set(owners), {A})

	def test_zt11_voucher_and_consumption_entries_stay_in_the_company(self):
		unit, abbr = "Mode Test D", "MTD"
		make_unit(unit, abbr)
		seed_stock(abbr, unit, "2026-05-01", {"Rice": (10, 500)})
		with login_session(unit):
			voucher = frappe.get_doc(
				{"doctype": "Cash Bank Voucher", "company": unit, "voucher_type": "Payment", "posting_date": "2026-05-10",
				 "mode": "Cash", "account_head": f"Miscellaneous - {abbr}", "amount": 10}
			).insert()
			voucher.submit()
			used = frappe.get_doc(
				{"doctype": "Material Consumption", "company": unit, "posting_date": "2026-05-11", "items": [{"item_code": "Rice", "qty": 1}]}
			).insert()
			used.submit()
			voucher.cancel()
			used.cancel()
		journals = frappe.get_all("GL Entry", filters={"voucher_no": voucher.journal_entry}, pluck="company")
		stock = frappe.get_all("Stock Ledger Entry", filters={"voucher_no": used.stock_entry}, pluck="company")
		self.assertEqual((set(journals), set(stock)), ({unit}, {unit}))
		self.assertGreaterEqual(len(journals), 2)

	def test_another_companys_warehouse_in_a_row_is_refused(self):
		make_unit("Mode Test E", "MTE")  # creates the items
		entry = frappe.get_doc(
			{"doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "company": A,
			 "items": [{"item_code": "Rice", "qty": 1, "basic_rate": 1, "t_warehouse": "Stores - MTB"}]}
		)
		with login_session(A):
			self.assertRaisesRegex(frappe.ValidationError, "belongs? to", entry.insert)

	def item(self, *rows, **kw):
		return frappe.get_doc(
			{"doctype": "Item", "item_code": f"ZT {frappe.generate_hash(length=6)}", "item_group": "All Item Groups", "stock_uom": "Nos",
			 "item_defaults": [{"company": c, **extra} for c, extra in rows], **kw}
		)  # fmt: skip

	def test_a_new_shared_record_may_hold_only_the_active_companys_rows(self):
		with login_session(A):
			self.item((A, {"default_warehouse": "Stores - MTA"})).insert()
			for bad in (self.item((B, {})), self.item((A, {}), (B, {"default_warehouse": "Stores - MTB"}))):
				self.assertRaisesRegex(frappe.ValidationError, "other companies", bad.insert)
			# rows that name no company are owned by the warehouse they point at
			reorder = {"warehouse": "Stores - MTB", "warehouse_reorder_level": 1, "warehouse_reorder_qty": 1, "material_request_type": "Purchase"}
			self.assertRaisesRegex(frappe.ValidationError, "other companies", self.item(reorder_levels=[reorder], is_stock_item=1).insert)
			supplier = frappe.get_doc(
				{"doctype": "Supplier", "supplier_name": f"ZT {frappe.generate_hash(length=6)}", "accounts": [{"company": B}]}
			)
			self.assertRaisesRegex(frappe.ValidationError, "other companies", supplier.insert)

	def test_editing_shared_rows_keeps_the_other_companys(self):
		item = self.item((A, {"default_warehouse": "Stores - MTA"}), (B, {"default_warehouse": "Stores - MTB"})).insert()
		with login_session(A):
			item = frappe.get_doc("Item", item.name)
			item.item_defaults[0].default_warehouse = "Finished Goods - MTA"
			item.save()
			self.assertEqual([r.default_warehouse for r in item.item_defaults], ["Finished Goods - MTA", "Stores - MTB"])
			for change in (lambda d: d.remove(d.item_defaults[1]), lambda d: d.set("item_defaults", [d.item_defaults[0]])):
				item = frappe.get_doc("Item", item.name)
				change(item)
				self.assertRaisesRegex(frappe.ValidationError, "other companies", item.save)
			self.assertRaisesRegex(frappe.ValidationError, "other companies", frappe.delete_doc, "Item", item.name)
			item = frappe.get_doc("Item", item.name)
			item.remove(item.item_defaults[0])  # one's own row may go
			item.save()

	def test_a_shared_row_cannot_point_at_another_companys_records(self):
		for scope in (lambda: company_context(A), lambda: login_session(A)):
			with scope():
				wrong = self.item((A, {"default_warehouse": "Stores - MTB"}))
				self.assertRaisesRegex(frappe.ValidationError, "belong|other companies", wrong.insert)

	def test_setup_mode_has_no_operations(self):
		create_company("Mode Test Root", "MTR")
		frappe.db.set_value("Company", "Mode Test Root", "is_group", 1)
		create_company("Mode Test Unready", "MTU", "Mode Test Root")
		frappe.db.set_single_value("Trust Settings", "root_company", "Mode Test Root")
		try:
			# a group and a company outside the trust cannot even be set up
			for outsider in ("Mode Test Root", A):
				self.assertIsNone(allowed_mode(outsider))
			self.assertEqual(setup_companies(), ["Mode Test Unready"])
			with login_session("Mode Test Unready"):
				self.assertEqual(current().mode, "setup")
				self.assertRaisesRegex(frappe.ValidationError, "Setup Only|setup records", require_company, "Mode Test Unready")
				self.assertRaisesRegex(frappe.ValidationError, "setup records", run_report)
				self.assertEqual(pending_work(), [])
		finally:
			frappe.db.set_single_value("Trust Settings", "root_company", None)

	def test_a_girl_who_moved_stays_in_the_old_records_only(self):
		for unit, abbr in (("Mode Test H", "MTH"), ("Mode Test I", "MTI")):
			make_unit(unit, abbr)
		old = make_student("Mode Test H", 1)
		girl = frappe.get_doc("Trust Student", old.student)
		girl.home_unit = "Mode Test I"
		girl.save()  # a script may move her
		with company_context("Mode Test H"):
			old.reload()
			old.save()  # her old enrollment still stands
			self.assertIsNone(foreign_link(old, "Mode Test H"))
		again = frappe.copy_doc(old)
		again.academic_year = "2027-28"
		self.assertEqual(foreign_link(again, "Mode Test H")[0], "Trust Student")
		stranger = make_student("Mode Test I", 2)
		row = frappe.get_doc({"doctype": "Student Enrollment", "student": stranger.student, "unit": "Mode Test H"})
		self.assertEqual(foreign_link(row, "Mode Test H")[0], "Trust Student")

	def test_a_linked_record_without_an_owner_is_refused(self):
		frappe.db.set_value("Account", "Cash - MTA", "company", "")
		try:
			self.assertEqual(foreign_link(journal(A, "Cash - MTA", "Cash - MTA"), A)[1:], ("Cash - MTA", ""))
		finally:
			frappe.db.set_value("Account", "Cash - MTA", "company", A)

	def test_a_switch_during_a_request_does_not_move_the_write(self):
		"""The request reads the selection once. A switch landing later cannot redirect it."""
		with login_session(A):
			mine = frappe.get_doc("Warehouse", "Stores - MTA")
			theirs = frappe.get_doc("Warehouse", "Stores - MTB")
			self.assertEqual(current().company, A)
			value = stored()
			frappe.cache.set(_key(), frappe.as_json({**value, "company": B, "revision": "later"}))
			mine.save()
			self.assertRaisesRegex(frappe.ValidationError, "You are working in", theirs.save)
			frappe.local.zohra_context = None  # the next request
			self.assertRaisesRegex(frappe.ValidationError, "You are working in Mode Test B", mine.save)
			theirs.reload()
			self.assertRaises(CompanyChanged, theirs.save)  # right company now, but the screen is old

	def test_zt08_every_owned_doctype_lists_and_opens_only_its_company(self):
		"""Two raw rows per owned DocType, one per company. Not business-valid records: ownership is all that is asked."""
		doctypes = [d for d in frappe.get_all("DocType", filters={"istable": 0, "issingle": 0, "is_virtual": 0}, pluck="name") if company_field(d)]
		skipped, made = {}, []
		for doctype in doctypes:
			if not frappe.db.table_exists(doctype):
				skipped[doctype] = "no table"
				continue
			field = company_field(doctype)
			# one profile per company: A and B have theirs from setUpClass
			for company, tag in () if doctype == "Trust Unit Profile" else ((A, "A"), (B, "B"), ("", "N")):
				doc = frappe.new_doc(doctype)
				doc.name = 900000 + ord(tag) if frappe.get_meta(doctype).autoname == "autoincrement" else f"ZT08-{tag}"
				doc.set(field, company)
				doc.db_insert()
			made.append((doctype, field))
		with login_session(A):
			for doctype, field in made:
				owners = set(frappe.get_list(doctype, pluck=field, limit_page_length=0))
				blank = {""} if doctype in SHARED_WHEN_BLANK or doctype == "Bank Account" else set()
				self.assertTrue(A in owners and owners <= {A} | blank | {None if blank else A}, f"{doctype}: {owners}")
				name = frappe.db.get_value(doctype, {field: B}, "name", order_by="creation desc")
				# the hook itself: some ERPNext controllers cannot load a raw row
				self.assertRaisesRegex(frappe.ValidationError, "You are working in", guard, frappe.get_doc(doctype, name), "onload")
		print(f"ZT-08: {len(made)} owned DocTypes checked, {len(skipped)} skipped {skipped}")

	def test_shared_master_keeps_other_companies_rows(self):
		mode = frappe.get_doc("Mode of Payment", "Cash")
		for company, abbr in ((A, "MTA"), (B, "MTB")):
			if not mode.get("accounts", {"company": company}):
				mode.append("accounts", {"company": company, "default_account": f"Cash - {abbr}"})
		mode.save()
		with login_session(A):
			mode = frappe.get_doc("Mode of Payment", "Cash")
			mode.get("accounts", {"company": B})[0].default_account = "Debtors - MTB"
			self.assertRaisesRegex(frappe.ValidationError, "settings of other companies", mode.save)
			mode.reload()
			mode.remove(mode.get("accounts", {"company": A})[0])
			mode.save()

	def test_a_report_runs_for_the_session_company_only(self):
		with login_session(A):
			self.assertRaisesRegex(frappe.ValidationError, "You are working in", run_report, {"company": B})
			run_report()
			self.assertEqual(frappe.parse_json(frappe.form_dict.filters)["company"], A)

	def test_a_job_keeps_its_own_company_whatever_the_session_selects(self):
		with login_session(B):
			self.assertEqual(run_for_company("zohra_trust.utils.active_company.get_active_company", A, "Administrator"), A)
			self.assertEqual(get_active_company(), B)
		self.assertIsNone(current())
		self.assertRaises(frappe.PermissionError, run_for_company, "frappe.ping", "No Such Company", "Administrator")
