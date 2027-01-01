"""The wrapped ERPNext functions and the posting rate rules (Phase 3A.2). See RUNTIME_REPLACEMENTS.md.

The first test fails after an ERPNext upgrade that changes a function we wrap or rely on. Read the new code,
adjust utils/pricing.py if needed, then update the fingerprint here and the revision in the document.
"""

import hashlib
import inspect
import json
from unittest.mock import patch

import frappe
from erpnext.buying import utils as buying_utils
from erpnext.controllers.buying_controller import BuyingController
from erpnext.stock import stock_ledger
from erpnext.stock.doctype.item import item as item_module
from erpnext.stock.doctype.stock_entry import stock_entry
from frappe.tests.utils import FrappeTestCase

from zohra_trust.api.buying import update_child_qty_rate
from zohra_trust.tests import pricing_data
from zohra_trust.tests.helpers import login_session
from zohra_trust.tests.pricing_data import RICE_RATE, A, B
from zohra_trust.utils import pricing

# ERPNext 16.64.0, d22758970c
FINGERPRINTS = {
	"get_purchase_voucher_details": "254a596dbc59f4e0",
	"item_last_purchase_rate": "c39200fdf9f22205",
	"_get_valuation_rate": "3b28097e03862089",
	"get_valuation_rate": "da96a79143556986",
	"insert_item_price": "56f94d970a64710c",
	"get_last_purchase_details": "71e88fc179d4c244",
	"update_last_purchase_rate": "8079243a9fa98bed",
	"on_submit": "7592cbae6bb307d5",
	"on_cancel": "50691a20dd74a7b8",
}


SEEN = []
PROBE = f"{__name__}.probe"


def probe(doc, method=None):
	"""Stands for any other code that runs during submit and cancel."""
	SEEN.append((method, pricing.rate_company(), bool(frappe.flags.zohra_all_companies)))


class TestUpgrade(FrappeTestCase):
	def test_the_erpnext_code_we_depend_on_has_not_changed(self):
		pricing.install()
		functions = [getattr(*places[0]).zohra_original for places in pricing.TARGETS.values()]
		functions += [buying_utils.update_last_purchase_rate, BuyingController.on_submit, BuyingController.on_cancel]
		found = {f.__name__: hashlib.sha256(inspect.getsource(f).encode()).hexdigest()[:16] for f in functions}
		self.assertEqual(found, FINGERPRINTS)

	def test_install_twice_wraps_once_and_reaches_every_importer(self):
		pricing.install()
		before = [getattr(m, n) for places in pricing.TARGETS.values() for m, n in places]
		pricing.install()
		self.assertEqual(before, [getattr(m, n) for places in pricing.TARGETS.values() for m, n in places])
		for places in pricing.TARGETS.values():
			for module, name in places:
				self.assertIs(getattr(module, name), getattr(*places[0]), (module.__name__, name))
				self.assertFalse(hasattr(getattr(module, name).zohra_original, "zohra_original"))
		self.assertIs(stock_entry.get_valuation_rate, stock_ledger.get_valuation_rate)

	def test_every_wrapper_is_erpnexts_own_function_elsewhere(self):
		"""A worker serving several sites keeps the wrappers; a site without the app, or a migration, must not notice."""
		calls = {
			"get_purchase_voucher_details": ("Purchase Order", "Rice"),
			"item_last_purchase_rate": ("x", 1, "Rice"),
			"get_last_purchase_details": ("Rice", "x", 1.0, 1.0),
			"_get_valuation_rate": ("Rice", "Setup Co"),
			"get_valuation_rate": ("Rice", "Stores - SC", "Stock Entry", "x"),
			"insert_item_price": (frappe._dict(),),
		}
		for away in (patch.object(frappe, "get_installed_apps", return_value=["frappe", "erpnext"]), patch.dict(frappe.flags, {"in_migrate": True})):
			with away:
				for places in pricing.TARGETS.values():
					wrapped = getattr(*places[0])
					seen = []
					stand_in = pricing.bind(wrapped.zohra_wrapper, lambda *a, **k: seen.append(a) or "native")
					with patch.dict(frappe.flags, {"zohra_buying_company": "Setup Co"}):
						self.assertEqual(stand_in(*calls[places[0][1]]), "native", places[0][1])
					self.assertEqual(seen[0][: len(calls[places[0][1]])], calls[places[0][1]])


class TestRatesWhenPosting(FrappeTestCase):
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

	def receipt(self, item, company=A, **row):
		abbr = {A: "SUA", B: "SUB"}[company]
		doc = frappe.get_doc(
			{"doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "purpose": "Material Receipt", "company": company,
			 "items": [{"item_code": item, "qty": 1, "t_warehouse": f"Hostel Store - {abbr}", **row}]}
		)  # fmt: skip
		return doc.insert()

	def test_a_receipt_takes_a_price_of_its_own_company_or_a_shared_one(self):
		# numbers no unit may see: typed on the item master, and B's own price
		frappe.db.set_value("Item", "Zt Jaggery", {"valuation_rate": 999, "standard_rate": 998})
		frappe.get_doc({"doctype": "Item Price", "item_code": "Zt Jaggery", "price_list": "Zt Buy SUB", "price_list_rate": 77}).insert()
		self.assertRaisesRegex(frappe.ValidationError, "No valuation rate", self.receipt, "Zt Jaggery")
		self.assertEqual(self.receipt("Zt Jaggery", B).items[0].basic_rate, 77)
		frappe.get_doc({"doctype": "Item Price", "item_code": "Zt Jaggery", "price_list": "Zt Common", "price_list_rate": 65}).insert()
		self.assertEqual(self.receipt("Zt Jaggery").items[0].basic_rate, 65)
		self.assertEqual(self.receipt("Zt Jaggery", basic_rate=5).items[0].basic_rate, 5)
		self.assertEqual(self.receipt("Zt Jaggery", allow_zero_valuation_rate=1).items[0].basic_rate, 0)

	def test_ledger_history_is_used_as_erpnext_uses_it(self):
		frappe.db.set_value("Item", "Rice", "valuation_rate", 999)
		self.assertEqual(stock_ledger.get_valuation_rate("Rice", "Hostel Store - SUA", "Stock Entry", "new", company=A), 40)
		self.assertEqual(self.receipt("Rice").items[0].basic_rate, 40)

	def test_a_reconciliation_takes_no_other_rate(self):
		def count(**row):
			doc = frappe.get_doc(
				{"doctype": "Stock Reconciliation", "company": A, "purpose": "Stock Reconciliation",
				 "expense_account": "Temporary Opening - SUA", "items": [{"item_code": "Zt Jaggery", "qty": 2, "warehouse": "Hostel Store - SUA", **row}]}
			)  # fmt: skip
			return doc.insert()

		frappe.db.set_value("Item", "Zt Jaggery", "valuation_rate", 999)
		frappe.get_doc({"doctype": "Item Price", "item_code": "Zt Jaggery", "price_list": "Zt Buy SUB", "price_list_rate": 77}).insert()
		self.assertRaisesRegex(frappe.ValidationError, "No valuation rate", count)
		self.assertEqual(count(valuation_rate=12).items[0].valuation_rate, 12)
		frappe.get_doc({"doctype": "Item Price", "item_code": "Zt Jaggery", "price_list": "Zt Buy SUA", "price_list_rate": 33}).insert()
		self.assertEqual(count().items[0].valuation_rate, 33)

	def test_one_companys_answer_is_not_cached_for_the_next(self):
		for company in (A, B, A):
			with patch.dict(frappe.flags, {"zohra_buying_company": company}):
				self.assertEqual(item_module.get_last_purchase_details("Rice")["base_net_rate"], RICE_RATE[company])

	def test_submit_and_cancel_keep_the_company_for_everything_but_the_site_wide_field(self):
		site_wide = lambda: frappe.db.get_value("Item", "Rice", "last_purchase_rate")  # noqa: E731
		SEEN.clear()
		frappe.flags.pop("zohra_buying_company", None)
		hooks = frappe.get_doc_hooks()
		extra = {**hooks, "Purchase Invoice": {**hooks.get("Purchase Invoice", {}), "on_submit": [PROBE], "on_cancel": [PROBE]}}
		with patch.object(frappe, "get_doc_hooks", return_value=extra), login_session(A):
			bill = pricing_data.buy(A, "2026-04-15", "Rice", 1, 53)  # later than A's, earlier than B's
			self.assertEqual(site_wide(), RICE_RATE[B])
			self.assertEqual(item_module.get_last_purchase_details("Rice")["base_net_rate"], 53)
			bill.cancel()
			self.assertEqual(site_wide(), RICE_RATE[B])
			self.assertEqual(item_module.get_last_purchase_details("Rice")["base_net_rate"], RICE_RATE[A])
		self.assertEqual(SEEN, [("on_submit", A, False), ("on_cancel", A, False)])
		self.assertEqual(frappe.get_all("Item Price", {"price_list": "Zt Common"}, pluck="price_list_rate"), [pricing_data.PRICE["Zt Common"]])

	def test_update_items_keeps_the_site_wide_rate(self):
		with login_session(A):
			order = frappe.get_doc(
				{"doctype": "Purchase Order", "company": A, "supplier": "General Supplier", "transaction_date": "2026-04-15", "schedule_date": "2026-04-30",
				 "items": [{"item_code": "Rice", "qty": 1, "rate": 53, "warehouse": "Hostel Store - SUA"}]}
			)  # fmt: skip
			order.insert()
			order.submit()
			row = order.items[0]
			items = [{"docname": row.name, "item_code": "Rice", "qty": 2, "rate": 54, "uom": row.uom, "conversion_factor": 1}]
			update_child_qty_rate(parent_doctype="Purchase Order", parent_doctype_name=order.name, trans_items=json.dumps(items))
			self.assertEqual(frappe.db.get_value("Item", "Rice", "last_purchase_rate"), RICE_RATE[B])
