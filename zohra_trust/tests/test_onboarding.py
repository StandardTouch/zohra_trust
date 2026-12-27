"""ZT-01 to ZT-03: the company tree, which units are offered, and the admin setup."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from zohra_trust.api.company import check_units, preview_unit, setup_unit, units
from zohra_trust.patches.unit_colours import execute as unit_colours
from zohra_trust.setup.create_unit import create_company, create_unit
from zohra_trust.utils.active_company import get_active_company, unit_setup
from zohra_trust.utils.sanction import get_unit_sanction
from zohra_trust.utils.units import check_colour, eligible_units, readiness

ROOT, A, B, C, X = "Tree Root", "Tree Unit A", "Tree Unit B", "Tree Unit C", "Tree Outside X"
SHARED = ("Item", "Supplier", "Mode of Payment", "Bank")


def values(company, abbr, **extra):
	return {
		"company": company, "abbr": abbr, "unit_type": "Hostel", "bank_name": "Tree Bank",
		"tracks_residents": 1, "tracks_food_statement": 1, "tracks_results": 1,
		"sanctioned_strength": 60, "grant_rate": 700, "effective_from": "2026-04-01", **extra,
	}  # fmt: skip


class TestOnboarding(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		create_company(ROOT, "TRT")
		frappe.db.set_value("Company", ROOT, "is_group", 1)
		create_company(X, "TRX")
		settings = frappe.get_single("Trust Settings")
		settings.trust_name = settings.trust_name or "Test Trust"
		settings.root_company = ROOT
		settings.save()
		for company, abbr in ((A, "TRA"), (B, "TRB")):
			setup_unit(values(company, abbr))

	@classmethod
	def tearDownClass(cls):
		super().tearDownClass()
		frappe.clear_document_cache("Trust Settings", "Trust Settings")

	def test_zt01_picker_has_the_ready_units_only(self):
		self.assertEqual(readiness(A), ([], readiness(A)[1]))
		self.assertEqual(eligible_units(), [A, B])
		self.assertEqual([u["name"] for u in units()["units"]], [A, B])
		self.assertEqual(frappe.db.get_value("Company", A, "parent_company"), ROOT)
		self.assertTrue(frappe.db.get_value("Company", A, "allow_account_creation_against_child_company"))
		# our heads were added to the unit even though the parent has none of them
		self.assertEqual(frappe.db.get_value("Account", "Vegetables - TRA", "custom_rp_head_out"), "Food")
		self.assertFalse(frappe.db.exists("Account", "Vegetables - TRT"))

	def test_zt02_third_unit_and_repeats(self):
		setup_unit(values(C, "TRC"))
		colours = {u["name"]: u["colour"] for u in units()["units"]}
		self.assertEqual(sorted(colours), [A, B, C])
		self.assertEqual(len(set(colours.values())), 3)
		counts = {dt: frappe.db.count(dt) for dt in (*SHARED, "Company", "Account", "Warehouse", "Bank Account", "Item Default")}
		setup_unit(values(C, "TRC"))
		create_unit(C, "TRC", sanctioned_strength=60, grant_rate=700, effective_from="2026-04-01", bank_name="Another Bank")
		unit_colours()
		after = {dt: frappe.db.count(dt) for dt in counts}
		self.assertEqual(after, counts)
		self.assertEqual({u["name"]: u["colour"] for u in units()["units"]}, colours)

	def test_setup_works_while_the_admin_is_in_another_unit(self):
		"""Found in the browser: the company guard refused the new unit's warehouse."""
		frappe.local.request = frappe._dict(headers={"X-Zohra-Company": A}, method="POST", path="/")
		try:
			setup_unit(values("Tree Unit D", "TRD"))
			self.assertEqual(get_active_company(), A)  # company mode is back on afterwards
		finally:
			frappe.local.request = None
		self.assertIn("Tree Unit D", eligible_units())
		frappe.delete_doc("Trust Unit Profile", "Tree Unit D")  # the other tests count the units

	def test_zt03_wrong_root_is_reported_and_not_moved(self):
		preview = preview_unit(values(X, "TRX"))
		self.assertIn("not moved automatically", " ".join(preview["blocking"]))
		self.assertRaises(frappe.ValidationError, setup_unit, values(X, "TRX"))
		self.assertFalse(frappe.db.get_value("Company", X, "parent_company"))
		self.assertFalse(frappe.db.exists("Trust Unit Profile", X))
		self.assertNotIn(X, eligible_units())
		self.assertIn(X, " ".join(check_units()["review"]))

	def test_zt03_incomplete_unit_is_left_out(self):
		cash = frappe.db.get_value("Company", B, "default_cash_account")
		frappe.db.set_value("Company", B, "default_cash_account", "Cash - TRA")  # another unit's account
		try:
			self.assertNotIn(B, eligible_units())
			self.assertIn("Default Cash Account", " ".join(readiness(B)[0]))
		finally:
			frappe.db.set_value("Company", B, "default_cash_account", cash)

	def test_preview_refuses_bad_input_and_writes_nothing(self):
		before = frappe.db.count("Company")
		for bad in (values("Tree New", "TRA"), values("Tree New", "TRN", sanctioned_strength=0), values(A, "ZZZ")):
			self.assertTrue(preview_unit(bad)["blocking"], bad)
		self.assertFalse(preview_unit(values("Tree New", "TRN"))["blocking"])
		self.assertEqual(frappe.db.count("Company"), before)

	def test_only_a_system_manager_sets_up_or_changes_the_parent(self):
		user = "tree.principal@example.com"
		frappe.get_doc(
			{"doctype": "User", "email": user, "first_name": "P", "send_welcome_email": 0, "roles": [{"role": "Principal"}]}
		).insert()
		frappe.set_user(user)
		try:
			for call in (lambda: preview_unit(values("Tree New", "TRN")), lambda: setup_unit(values("Tree New", "TRN")), check_units):
				self.assertRaises(frappe.PermissionError, call)
			settings = frappe.get_doc("Trust Settings")
			settings.root_company = None
			self.assertRaises(frappe.PermissionError, settings.save)
		finally:
			frappe.set_user("Administrator")

	def test_light_colour_is_refused(self):
		self.assertRaises(frappe.ValidationError, check_colour, "#ffff00")
		check_colour("#1d4ed8")

	def test_without_a_parent_company_only_configured_units_are_offered(self):
		frappe.db.set_single_value("Trust Settings", "root_company", None)
		try:
			out = units()
			names = [u["name"] for u in out["units"]]
			self.assertTrue({A, B} <= set(names))
			self.assertNotIn(X, names)  # no unit profile: never offered
			self.assertIn("Trust Settings", out["message"])
		finally:
			frappe.db.set_single_value("Trust Settings", "root_company", ROOT)

	def test_an_invalid_parent_offers_nothing(self):
		frappe.db.set_single_value("Trust Settings", "root_company", X)  # not a group
		try:
			out = units()
			self.assertEqual(out["units"], [])
			self.assertTrue(out["message"])
			self.assertTrue(preview_unit(values("Tree New", "TRN"))["blocking"])
			frappe.get_doc(
				{"doctype": "User", "email": "tree.clerk@example.com", "first_name": "C", "send_welcome_email": 0, "roles": [{"role": "Data Entry"}]}
			).insert()
			frappe.set_user("tree.clerk@example.com")
			self.assertIn("administrator", units()["message"])
		finally:
			frappe.set_user("Administrator")
			frappe.db.set_single_value("Trust Settings", "root_company", ROOT)

	def test_the_parent_company_cannot_be_cleared(self):
		settings = frappe.get_doc("Trust Settings")
		settings.root_company = None
		self.assertRaisesRegex(frappe.ValidationError, "cannot be cleared", settings.save)

	# existing companies

	def test_custom_bank_ledger_is_used(self):
		existing_company("Tree Own Bank", "TOB", banks=["SBI"])
		setup_unit(values("Tree Own Bank", "TOB"))
		self.assertEqual(mode_account("Cheque", "Tree Own Bank"), "SBI - TOB")
		self.assertFalse(frappe.db.exists("Account", "Bank - TOB"))
		self.discard("Tree Own Bank")

	def test_several_banks_need_a_choice_unless_one_is_the_default(self):
		existing_company("Tree Two Banks", "TTB", banks=["SBI", "Canara"])
		preview = preview_unit(values("Tree Two Banks", "TTB"))
		self.assertEqual(preview["bank_choices"], ["Canara - TTB", "SBI - TTB"])
		self.assertRaises(frappe.ValidationError, setup_unit, values("Tree Two Banks", "TTB"))
		self.assertRaises(frappe.ValidationError, setup_unit, values("Tree Two Banks", "TTB", bank_account="Bank - TRA"))
		frappe.db.set_value("Bank Account", {"account": "SBI - TTB"}, "is_default", 1)
		self.assertFalse(preview_unit(values("Tree Two Banks", "TTB"))["blocking"])
		setup_unit(values("Tree Two Banks", "TTB", bank_account="Canara - TTB"))
		self.assertEqual(mode_account("Wire Transfer", "Tree Two Banks"), "Canara - TTB")
		# a repeat keeps the mapping and asks nothing
		setup_unit(values("Tree Two Banks", "TTB"))
		self.assertEqual(mode_account("Wire Transfer", "Tree Two Banks"), "Canara - TTB")
		self.discard("Tree Two Banks")

	def test_incomplete_defaults_are_repaired_or_block(self):
		existing_company("Tree Bare", "TBR")
		frappe.db.set_value("Company", "Tree Bare", "default_cash_account", None)
		preview = preview_unit(values("Tree Bare", "TBR"))
		self.assertFalse(preview["blocking"])
		self.assertIn("Cash - TBR", " ".join(preview["repair"]))
		# two candidates: setup must not guess
		account("Petty", "TBR", "Tree Bare", "Cash In Hand", "Cash")
		self.assertIn("Default Cash Account", " ".join(preview_unit(values("Tree Bare", "TBR"))["blocking"]))
		frappe.db.set_value("Account", "Petty - TBR", "disabled", 1)
		setup_unit(values("Tree Bare", "TBR"))
		self.assertEqual(frappe.db.get_value("Company", "Tree Bare", "default_cash_account"), "Cash - TBR")
		self.discard("Tree Bare")

	def test_other_case_and_spaces_mean_the_same_company(self):
		existing_company("Tree Case", "TCS")
		count = frappe.db.count("Company")
		setup_unit(values("  tree case ", "tcs"))
		self.assertEqual(frappe.db.count("Company"), count)
		self.assertEqual(frappe.db.get_value("Trust Unit Profile", "Tree Case", "company"), "Tree Case")
		self.assertEqual(frappe.db.get_value("Company", "Tree Case", ["name", "abbr"]), ("Tree Case", "TCS"))
		self.discard("Tree Case")

	def test_heads_made_before_setup_get_their_mappings_and_keep_set_ones(self):
		existing_company("Tree Heads", "THD")
		account("Vegetables", "THD", "Tree Heads", "Indirect Expenses")
		account("Food", "THD", "Tree Heads", "Indirect Expenses", custom_rp_head_out="Kitchen")
		account("Mutton", "THD", "Tree Heads", "Indirect Expenses", custom_rp_head_out="Meat")
		setup_unit(values("Tree Heads", "THD"))
		fields = ["custom_on_food_statement", "custom_statement_order", "custom_rp_head_out"]
		self.assertEqual(frappe.db.get_value("Account", "Vegetables - THD", fields), (1, 1, "Food"))
		self.assertEqual(frappe.db.get_value("Account", "Food - THD", "custom_rp_head_out"), "Kitchen")
		self.assertEqual(frappe.db.get_value("Account", "Mutton - THD", fields), (0, 0, "Meat"))
		self.discard("Tree Heads")

	def test_grant_rate_is_needed_unless_the_unit_receives_none(self):
		for rate in (None, "", 0, -1):
			self.assertIn("grant", " ".join(preview_unit(values("Tree New", "TRN", grant_rate=rate))["blocking"]), rate)
		self.assertRaises(frappe.ValidationError, setup_unit, values("Tree New", "TRN", grant_rate=""))
		self.assertFalse(preview_unit(values("Tree New", "TRN", grant_rate="", receives_grant=0))["blocking"])
		self.assertRaises(frappe.ValidationError, create_unit, "Tree New", "TRN", sanctioned_strength=5)

	def test_an_existing_profile_is_preserved(self):
		def snapshot():
			doc = frappe.get_doc("Trust Unit Profile", A)
			return doc.colour, doc.ration_warehouse, doc.modified, [(r.sanctioned_strength, r.grant_rate, r.effective_from) for r in doc.sanctions]

		before = snapshot()
		setup_unit(values(A, "TRA", sanctioned_strength=999, grant_rate=1, colour="#1d4ed8"))
		self.assertEqual(snapshot(), before)

	def test_unusable_records_keep_a_unit_out(self):
		"""Each case breaks one record of unit B in place, checks, and puts it back."""
		values_of = lambda dt, name, field: frappe.db.get_value(dt, name, field)
		bank = values_of("Bank Account", {"company": B, "is_company_account": 1}, "name")
		cost_center = values_of("Company", B, "cost_center")
		cash_row = values_of("Mode of Payment Account", {"parent": "Cash", "company": B}, "name")
		cases = (
			("Bank Account", bank, "disabled", 1, "Bank Account"),
			("Account", "Bank - TRB", "disabled", 1, "Bank Account"),
			("Account", "Bank - TRB", "company", A, "Bank Account"),
			("Account", "Bank - TRB", "account_type", "Cash", "Bank Account"),
			("Account", "Bank - TRB", "is_group", 1, "Bank Account"),
			("Mode of Payment Account", cash_row, "default_account", "Cash - TRA", "Cash mode"),
			("Mode of Payment Account", cash_row, "default_account", "Bank - TRB", "Cash mode"),
			("Mode of Payment", "Cash", "enabled", 0, "Cash mode"),
			("Account", "Cash - TRB", "disabled", 1, "Default Cash Account"),
			("Company", B, "default_cash_account", "Bank - TRB", "Default Cash Account"),
			("Company", B, "default_payable_account", "Cash - TRB", "Default Payable Account"),
			("Cost Center", cost_center, "disabled", 1, "Cost Center"),
			("Cost Center", cost_center, "is_group", 1, "Cost Center"),
			("Warehouse", "Hostel Store - TRB", "disabled", 1, "Ration Warehouse"),
			("Warehouse", "Hostel Store - TRB", "is_group", 1, "Ration Warehouse"),
			("Warehouse", "Hostel Store - TRB", "company", A, "Ration Warehouse"),
		)
		self.assertEqual(readiness(B)[0], [])
		for doctype, name, field, value, expected in cases:
			old = values_of(doctype, name, field)
			frappe.db.set_value(doctype, name, field, value)
			try:
				self.assertIn(expected, " ".join(readiness(B)[0]), (doctype, field, value))
				self.assertNotIn(B, eligible_units())
			finally:
				frappe.db.set_value(doctype, name, field, old)
		self.assertEqual(readiness(B)[0], [])

	def test_expired_sanction_warns_and_keeps_the_unit(self):
		row = frappe.db.get_value("Unit Sanction", {"parent": A}, "name")
		frappe.db.set_value("Unit Sanction", row, "effective_to", "2026-05-31")
		try:
			self.assertIn(A, eligible_units())
			self.assertIn("in force today", " ".join(readiness(A)[1]))
			self.assertEqual(get_unit_sanction(A, "2026-05-15").strength, 60)  # history still works
			self.assertIsNone(get_unit_sanction(A, "2026-06-15"))  # and later entries are still refused
		finally:
			frappe.db.set_value("Unit Sanction", row, "effective_to", None)

	def test_bad_colours_give_a_clear_message(self):
		for colour in ("#zzzzzz", "#12", "red", "#1d4ed8;x"):
			self.assertRaisesRegex(frappe.ValidationError, "must look like", check_colour, colour)
			self.assertIn("must look like", " ".join(preview_unit(values("Tree New", "TRN", colour=colour))["blocking"]))

	def test_a_failure_half_way_leaves_nothing(self):
		counts = {dt: frappe.db.count(dt) for dt in ("Company", "Account", "Warehouse", "Bank Account", "Item Default", "Mode of Payment Account")}
		with patch("zohra_trust.setup.create_unit.create_profile", side_effect=RuntimeError("boom")):
			self.assertRaises(RuntimeError, setup_unit, values("Tree Broken", "TBK"))
		self.assertEqual({dt: frappe.db.count(dt) for dt in counts}, counts)
		self.assertIsNone(frappe.flags.zohra_setup_company)

	def test_the_setup_exception_covers_one_company_only(self):
		frappe.local.request = frappe._dict(headers={"X-Zohra-Company": A}, method="POST", path="/")
		try:
			other = frappe.get_doc("Warehouse", "Hostel Store - TRB")
			with unit_setup(X):
				self.assertRaisesRegex(frappe.ValidationError, "You are working in", other.save)
				self.assertEqual(set(frappe.get_list("Warehouse", pluck="company")), {A})  # lists stay filtered
				frappe.get_doc("Warehouse", "Stores - TRX").save()
			self.assertRaisesRegex(frappe.ValidationError, "You are working in", frappe.get_doc("Warehouse", "Stores - TRX").save)
			with self.assertRaises(RuntimeError), unit_setup(X):
				raise RuntimeError
			self.assertIsNone(frappe.flags.zohra_setup_company)
			frappe.set_user("Guest")
			with self.assertRaises(frappe.PermissionError), unit_setup(X):
				pass
		finally:
			frappe.set_user("Administrator")
			frappe.local.request = None

	def test_picker_queries_do_not_grow_with_units(self):
		def queries():
			real, count = frappe.db.sql, []
			with patch.object(frappe.db, "sql", side_effect=lambda *a, **k: count.append(1) or real(*a, **k)):
				units()
			return len(count)

		units()
		before = queries()
		existing_company("Tree Extra", "TEX")
		setup_unit(values("Tree Extra", "TEX"))
		units()
		self.assertEqual(queries(), before)
		self.discard("Tree Extra")

	def discard(self, company):
		"""Tests in a class share one transaction; the others count the units."""
		frappe.delete_doc("Trust Unit Profile", company)


def account(name, abbr, company, parent, account_type="Expense Account", **extra):
	frappe.get_doc(
		{"doctype": "Account", "account_name": name, "company": company, "parent_account": f"{parent} - {abbr}", "account_type": account_type, **extra}
	).insert()


def existing_company(company, abbr, banks=()):
	"""A company made by hand on the Company form, before any setup."""
	create_company(company, abbr, ROOT)
	for bank in banks:
		account(bank, abbr, company, "Bank Accounts", "Bank")
		if not frappe.db.exists("Bank", f"{bank} Bank"):
			frappe.get_doc({"doctype": "Bank", "bank_name": f"{bank} Bank"}).insert()
		frappe.get_doc(
			{"doctype": "Bank Account", "account_name": f"{company} {bank}", "bank": f"{bank} Bank", "account": f"{bank} - {abbr}", "company": company, "is_company_account": 1}
		).insert()


def mode_account(mode, company):
	return frappe.db.get_value("Mode of Payment Account", {"parent": mode, "company": company}, "default_account")
