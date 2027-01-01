"""Price lists in unit setup and in the readiness report (Phase 3A.2). Nothing is assigned by itself."""

import frappe
from frappe.tests.utils import FrappeTestCase

from zohra_trust.api import prices
from zohra_trust.tests import pricing_data
from zohra_trust.tests.pricing_data import A, B, C


class TestPriceReadiness(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.state = pricing_data.build()

	@classmethod
	def tearDownClass(cls):
		frappe.db.rollback()
		pricing_data.remove(cls.state)
		super().tearDownClass()

	def tearDown(self):
		frappe.db.rollback()

	def step(self, company, action=None, price_list=None):
		v = frappe._dict(company=company, abbr=frappe.db.get_value("Company", company, "abbr"), price_list_action=action, price_list=price_list)
		result = {"blocking": [], "repair": [], "warnings": [], "preserved": []}
		prices.check_step(v, result)
		return v, result

	def chosen(self, company):
		return frappe.db.get_value("Trust Unit Profile", company, "unit_buying_price_list")

	def test_setup_offers_only_lists_the_unit_may_use(self):
		self.assertEqual(self.step(A)[1]["price_lists"], {"own": ["Zt Buy SUA"], "shared": ["Zt Common"]})
		for action, name in ((prices.OWN, "Zt Buy SUB"), (prices.OWN, "Zt Unassigned"), (prices.SHARED, "Standard Buying"), (prices.CREATE, "Zt Common")):
			with self.subTest(action=action, name=name):
				self.assertTrue(self.step(A, action, name)[1]["blocking"])

	def test_each_choice_of_the_step(self):
		for action, name, expected in ((prices.SHARED, "Zt Common", "Zt Common"), (prices.OWN, "Zt Buy SUA", "Zt Buy SUA"), (prices.CREATE, "", "SUA Buying"), (prices.NONE, "", "SUA Buying")):
			with self.subTest(action=action):
				v, result = self.step(A, action, name)
				self.assertEqual(result["blocking"], [])
				prices.apply_step(v)
				self.assertEqual(self.chosen(A), expected)
		self.assertEqual(frappe.db.get_value("Price List", "SUA Buying", "custom_company"), A)
		frappe.db.set_value("Trust Unit Profile", A, "unit_buying_price_list", None)
		self.assertTrue(self.step(A, prices.NONE)[1]["warnings"])

	def test_report_names_every_problem_and_changes_nothing(self):
		frappe.db.set_value("Trust Unit Profile", A, "unit_buying_price_list", "Zt Buy SUB")
		frappe.db.set_value("Trust Unit Profile", C, "unit_buying_price_list", None)
		frappe.db.set_value("Price List", "Zt Buy SUB", "custom_shared", 1)
		report = prices.readiness()
		self.assertIn("Zt Unassigned (1 item prices)", report["unassigned"])
		self.assertTrue(any(row.startswith("Standard Buying") for row in report["unassigned"]))
		self.assertEqual(report["conflicting"], ["Zt Buy SUB (1 item prices)"])
		self.assertIn(C, report["without_default"])
		self.assertEqual(report["wrong_mapping"], [])  # shared, so A may use it
		frappe.db.set_value("Price List", "Zt Buy SUB", {"custom_shared": 0, "enabled": 1})
		self.assertEqual(len(prices.readiness()["wrong_mapping"]), 1)
		frappe.db.set_value("Price List", "Zt Common", "enabled", 0)
		self.assertIn("Zt Common (1 item prices)", prices.readiness()["disabled"])
		self.assertFalse(frappe.db.get_value("Price List", "Standard Buying", "custom_shared"))

	def test_assignment_is_validated_before_it_is_made(self):
		for args in (("Zt Buy SUA", B, 0), ("Zt Buy SUA", A, 1), ("Standard Selling", A, 0)):
			with self.subTest(args=args):
				self.assertTrue(prices.preview_assignment(*args)["blocking"])
				self.assertRaises(frappe.ValidationError, prices.assign, *args)
		self.assertFalse(prices.preview_assignment("Zt Unassigned", B, 0)["blocking"])
		self.assertIsNone(frappe.db.get_value("Price List", "Zt Unassigned", "custom_company"))
		prices.assign("Zt Unassigned", B, 0)
		self.assertEqual(frappe.db.get_value("Price List", "Zt Unassigned", "custom_company"), B)

	def test_only_a_system_manager(self):
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user("Guest")
		for call in (prices.readiness, lambda: prices.preview_assignment("Zt Common"), lambda: prices.assign("Zt Common")):
			self.assertRaises(frappe.PermissionError, call)
