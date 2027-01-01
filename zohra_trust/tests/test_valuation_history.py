"""Posting rate rules and historical reposting (Phase 3A.2). All data is fictional.

A repost must leave quantities, valuation rates and stock values as posted, whatever the price lists or the
item master say today. A backdated purchase is the exception: ERPNext recalculates later entries from it.
"""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from zohra_trust.api.prices import valuation_preflight
from zohra_trust.tests import pricing_data
from zohra_trust.tests.pricing_data import A, B
from zohra_trust.utils import pricing

ITEM = "Zt Jaggery"  # no stock and no purchase in A
STORE = {A: "Hostel Store - SUA", B: "Hostel Store - SUB"}


class TestValuationHistory(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.state = pricing_data.build()

	@classmethod
	def tearDownClass(cls):
		frappe.db.rollback()
		pricing_data.remove(cls.state)
		super().tearDownClass()

	def setUp(self):
		frappe.db.set_single_value("Stock Settings", "allow_negative_stock", 1)
		frappe.clear_document_cache("Stock Settings", "Stock Settings")
		frappe.db.delete("Item Price", {"item_code": ITEM})  # B's purchase in the fixtures made one

	def tearDown(self):
		frappe.flags.through_repost_item_valuation = False
		frappe.db.rollback()
		frappe.clear_cache()

	def price(self, price_list, rate, **values):
		values.setdefault("valid_from", "2026-04-01")  # ERPNext would default it to today
		return frappe.get_doc({"doctype": "Item Price", "item_code": ITEM, "price_list": price_list, "price_list_rate": rate, **values}).insert()

	def move(self, qty, date="2026-05-10", company=A, item=ITEM, **row):
		"""qty > 0 receives, qty < 0 issues."""
		purpose = "Material Receipt" if qty > 0 else "Material Issue"
		warehouse = "t_warehouse" if qty > 0 else "s_warehouse"
		doc = frappe.get_doc(
			{"doctype": "Stock Entry", "stock_entry_type": purpose, "purpose": purpose, "company": company,
			 "set_posting_time": 1, "posting_date": date, "posting_time": "10:00:00",
			 "items": [{"item_code": item, "qty": abs(qty), warehouse: STORE[company], **row}]}
		)  # fmt: skip
		doc.insert()
		doc.submit()
		return doc

	def ledger(self, *vouchers):
		return [
			frappe.db.get_value(
				"Stock Ledger Entry", {"voucher_no": doc.name, "is_cancelled": 0},
				["actual_qty", "qty_after_transaction", "valuation_rate", "stock_value", "stock_value_difference"],
			)
			for doc in vouchers
		]  # fmt: skip

	def repost(self, *vouchers):
		for doc in vouchers:
			entry = frappe.get_doc(
				{"doctype": "Repost Item Valuation", "based_on": "Transaction", "voucher_type": doc.doctype,
				 "voucher_no": doc.name, "company": doc.company, "posting_date": doc.posting_date, "posting_time": doc.posting_time}
			)  # fmt: skip
			entry.insert()
			entry.submit()
			self.assertEqual(frappe.db.get_value(entry.doctype, entry.name, "status"), "Completed")
			frappe.flags.through_repost_item_valuation = False

	def change_every_price(self):
		frappe.db.set_value("Item", ITEM, {"valuation_rate": 999, "standard_rate": 998})
		frappe.db.set_value("Item Price", {"item_code": ITEM}, "price_list_rate", 500)
		self.price("Zt Buy SUA", 600, valid_from="2026-05-01")

	def assert_repost_changes_nothing(self, *vouchers):
		before = self.ledger(*vouchers)
		self.change_every_price()
		self.repost(*vouchers)
		self.assertEqual(self.ledger(*vouchers), before)

	# --- choosing a price ---------------------------------------------------------------------------

	def test_the_price_valid_on_the_posting_date_is_taken(self):
		self.price("Zt Buy SUA", 30, valid_from="2026-04-01", valid_upto="2026-04-30")
		self.price("Zt Buy SUA", 33, valid_from="2026-05-01", valid_upto="2026-05-31")
		self.price("Zt Buy SUA", 90, valid_from="2026-07-01")
		self.price("Zt Buy SUA", 70, supplier="General Supplier", valid_from="2026-05-05")
		# touching an old row must not make it the current one
		frappe.db.set_value("Item Price", {"item_code": ITEM, "price_list_rate": 30}, "modified", "2030-01-01")
		for date, rate in (("2026-04-15", 30), ("2026-05-10", 33), ("2026-06-15", None), ("2026-08-01", 90), ("2026-03-01", None)):
			with self.subTest(date=date):
				self.assertEqual(pricing.approved_price(ITEM, A, date), rate)

	def test_shared_lists_count_only_when_the_unit_has_none_and_they_agree(self):
		frappe.get_doc({"doctype": "Price List", "price_list_name": "Zt Common 2", "buying": 1, "currency": "INR", "custom_shared": 1}).insert()
		self.price("Zt Common", 65)
		self.assertEqual(pricing.approved_price(ITEM, A, "2026-05-10"), 65)
		other = self.price("Zt Common 2", 80)
		self.assertIsNone(pricing.approved_price(ITEM, A, "2026-05-10"))
		self.assertRaisesRegex(frappe.ValidationError, "No valuation rate", self.move, 1)
		self.price("Zt Buy SUA", 33)
		self.assertEqual(pricing.approved_price(ITEM, A, "2026-05-10"), 33)  # the unit's own list decides
		frappe.db.set_value("Item Price", {"price_list": "Zt Buy SUA", "item_code": ITEM}, "price_list_rate", 0)
		frappe.db.set_value("Price List", "Zt Common 2", "enabled", 0)
		self.assertEqual(pricing.approved_price(ITEM, A, "2026-05-10"), 65, other.name)
		frappe.db.set_value("Price List", "Zt Common", "currency", "USD")
		self.assertIsNone(pricing.approved_price(ITEM, A, "2026-05-10"))

	def test_units_batches_and_negotiated_prices(self):
		self.price("Zt Buy SUA", 70, supplier="General Supplier")
		self.assertIsNone(pricing.approved_price(ITEM, A, "2026-05-10"))
		# only a price per bag: converted by the item's own factor
		frappe.db.set_value("Item Price", self.price("Zt Buy SUA", 1000).name, {"item_code": "Zt Wheat", "uom": "Zt Bag"})
		self.assertEqual(pricing.approved_price("Zt Wheat", A, "2026-05-10"), 40)
		self.price("Zt Buy SUA", 33)
		frappe.db.set_value("Item Price", self.price("Zt Buy SUA", 44, valid_from="2026-05-02").name, "batch_no", "ZT-1")
		self.assertEqual(pricing.approved_price(ITEM, A, "2026-05-10", "ZT-1"), 44)
		self.assertEqual(pricing.approved_price(ITEM, A, "2026-05-10"), 33)

	# --- zero ---------------------------------------------------------------------------------------

	def test_zero_is_posted_only_when_asked_for(self):
		frappe.db.set_value("Item", ITEM, "valuation_rate", 999)
		self.assertRaisesRegex(frappe.ValidationError, "No valuation rate", self.move, -1)
		frappe.db.rollback()
		frappe.db.set_single_value("Stock Settings", "allow_negative_stock", 1)
		free = self.move(1, allow_zero_valuation_rate=1)
		self.assertEqual(self.ledger(free)[0][2:4], (0, 0))
		self.assert_repost_changes_nothing(free)

	def test_where_erpnext_had_no_rate_either_zero_stays_possible(self):
		issue = self.move(-1)  # no rate anywhere: ERPNext posts zero with perpetual inventory off
		self.assertEqual(self.ledger(issue)[0][2], 0)
		self.assert_repost_changes_nothing(issue)

	# --- reposting ------------------------------------------------------------------------------------

	def test_negative_stock_without_history_keeps_its_rate(self):
		self.price("Zt Buy SUA", 33)
		issue = self.move(-2)
		self.assertEqual(self.ledger(issue)[0][:4], (-2, -2, 33, -66))
		self.assert_repost_changes_nothing(issue)

	def test_an_entry_valued_from_the_item_master_before_the_restriction_keeps_its_rate(self):
		frappe.db.set_value("Item", ITEM, "valuation_rate", 25)
		with patch.object(pricing, "active", return_value=False):
			issue = self.move(-2)
		self.assertEqual(self.ledger(issue)[0][2], 25)
		self.assert_repost_changes_nothing(issue)

	def test_the_preflight_lists_only_entries_without_history(self):
		self.price("Zt Buy SUA", 33)
		alone = self.move(-2, "2026-05-01")
		self.move(10, "2026-05-02", basic_rate=40)
		later = self.move(-1, "2026-05-03")
		found = [row.voucher_no for row in valuation_preflight() if row.item_code == ITEM]
		self.assertEqual(found, [alone.name])
		self.assertNotIn(later.name, found)

	def test_entries_with_history_keep_their_rates(self):
		entries = (self.move(10, "2026-05-01", basic_rate=40), self.move(-2, "2026-05-02"), self.move(5, "2026-05-03", basic_rate=46))
		self.assert_repost_changes_nothing(*entries)

	def test_a_backdated_purchase_revalues_from_the_purchase_not_the_price_list(self):
		self.price("Zt Buy SUA", 33)
		issue = self.move(-2, "2026-05-10")
		frappe.db.set_value("Item Price", {"item_code": ITEM}, "price_list_rate", 90)
		receipt = self.move(10, "2026-05-01", basic_rate=40)
		after = self.ledger(issue)[0]
		self.assertEqual(after[:4], (-2, 8, 40, 320))
		self.assert_repost_changes_nothing(receipt, issue)

	def test_cancel_and_repost(self):
		first = self.move(10, "2026-05-01", basic_rate=40)
		second = self.move(10, "2026-05-02", basic_rate=50)
		issue = self.move(-2, "2026-05-03")
		second.cancel()
		self.assertEqual(self.ledger(issue)[0][:4], (-2, 8, 40, 320))
		self.assert_repost_changes_nothing(first, issue)

	def test_a_stock_reconciliation_keeps_its_rate(self):
		self.price("Zt Buy SUA", 33)
		count = frappe.get_doc(
			{"doctype": "Stock Reconciliation", "company": A, "purpose": "Stock Reconciliation", "set_posting_time": 1,
			 "posting_date": "2026-05-01", "posting_time": "09:00:00", "expense_account": "Temporary Opening - SUA",
			 "items": [{"item_code": ITEM, "qty": 4, "warehouse": STORE[A]}]}
		)  # fmt: skip
		count.insert()
		count.submit()
		self.assertEqual(self.ledger(count)[0][2], 33)
		self.assert_repost_changes_nothing(count, self.move(-1))

	def test_each_company_is_valued_from_its_own_prices(self):
		self.price("Zt Buy SUA", 33)
		frappe.db.delete("Stock Ledger Entry", {"item_code": ITEM, "company": B})
		frappe.db.delete("Bin", {"item_code": ITEM, "warehouse": STORE[B]})
		self.price("Zt Buy SUB", 77)
		a, b = self.move(-1), self.move(-1, company=B)
		self.assertEqual((self.ledger(a)[0][2], self.ledger(b)[0][2]), (33, 77))
		self.assert_repost_changes_nothing(a, b)
