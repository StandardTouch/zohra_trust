"""Buying rates, price lists, valuation and document mapping belong to one company (Phase 3A.1), over real HTTP."""

import json
from unittest.mock import patch

import frappe
from erpnext.stock import get_item_details
from frappe.tests.utils import FrappeTestCase
from frappe.utils import today

from zohra_trust.tests import pricing_data
from zohra_trust.tests import test_company_surfaces as surfaces_tests
from zohra_trust.tests.pricing_data import BAG, GAS_RATE, JAGGERY_RATE, PRICE, RICE_RATE, A, B, C
from zohra_trust.tests.surface_data import RATE, UNITS
from zohra_trust.tests.test_company_session import Device
from zohra_trust.utils import company_context, pricing, surfaces

USER = "zt-pricing@example.com"
DETAILS = "erpnext.stock.get_item_details"
LISTS = {A: "Zt Buy SUA", B: "Zt Buy SUB", C: "Zt Common"}
PO = "erpnext.buying.doctype.purchase_order.purchase_order"


class TestCompanyPricing(FrappeTestCase):
	error = None

	def post(self, device, method, args):
		response = device.call("post", f"/api/method/{method}", json=args)
		body = response.json or {}
		self.error = (body.get("exception") or body.get("exc_type"), body.get("_server_messages"))
		return response.status_code, {k: body[k] for k in ("message", "docs", "data") if k in body}

	answer = surfaces_tests.TestCompanySurfaces.answer
	assert_only = surfaces_tests.TestCompanySurfaces.assert_only

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.state = pricing_data.build()
		cls.password = frappe.generate_hash(length=24)
		roles = (*surfaces_tests.ROLES, "Purchase Manager", "Purchase Master Manager")
		frappe.get_doc(
			{"doctype": "User", "email": USER, "first_name": "Zt Pricing", "send_welcome_email": 0, "new_password": cls.password,
			 "roles": [{"role": r} for r in roles]}
		).insert()  # fmt: skip
		frappe.db.commit()

	@classmethod
	def tearDownClass(cls):
		frappe.set_user("Administrator")
		frappe.delete_doc("User", USER, force=True, ignore_permissions=True)
		pricing_data.remove(cls.state)
		super().tearDownClass()

	def device(self, company=None, user=USER):
		if user == "Administrator":
			device = surfaces_tests.administrator()
		else:
			device = Device()
			self.assertEqual(device.login(user, self.password), 200)
		if company:
			self.assertEqual(device.switch(company).status_code, 200)
		return device

	def people(self, company):
		return [(user, self.device(company, user)) for user in (USER, "Administrator")]

	def details(self, device, company, item="Rice", doctype="Purchase Order", **ctx):
		ctx = {
			"item_code": item, "company": company, "doctype": doctype, "supplier": "General Supplier", "currency": "INR",
			"conversion_rate": 1, "transaction_date": today(), "price_list": LISTS[company], "buying_price_list": LISTS[company],
			"price_list_currency": "INR", "plc_conversion_rate": 1, "qty": 1, **ctx,
		}  # fmt: skip
		return self.answer(device, f"{DETAILS}.get_item_details", {"ctx": json.dumps(ctx)})

	def test_last_rate_and_price_follow_the_company(self):
		for user, device in self.people(A):
			for company in (A, B, C, A):
				device.switch(company)
				with self.subTest(user=user, company=company):
					out = self.details(device, company)
					self.assertEqual(out["last_purchase_rate"], RICE_RATE[company])
					self.assertEqual(out["price_list_rate"], PRICE[LISTS[company]])
					gas = self.details(device, company, "Zt Gas", "Purchase Invoice")
					self.assertEqual(gas.get("last_purchase_rate") or 0, GAS_RATE.get(company, 0))
					jaggery = self.details(device, company, "Zt Jaggery")
					self.assertEqual(jaggery["last_purchase_rate"], JAGGERY_RATE if company == B else 0)
					self.assertEqual(jaggery.get("price_list_rate") or 0, 0)

	def test_units_of_purchase(self):
		device = self.device(A)
		self.assertEqual(self.details(device, A, "Zt Wheat")["last_purchase_rate"], 1000 / BAG)
		bag = self.details(device, A, "Zt Wheat", uom="Zt Bag", conversion_factor=BAG)
		self.assertEqual(bag["last_purchase_rate"], 1000)

	def test_valuation(self):
		for user, device in self.people(A):
			for company in (A, B, C):
				device.switch(company)
				abbr = UNITS[company]
				args = {"item_code": "Rice", "company": company, "warehouse": f"Hostel Store - {abbr}"}
				with self.subTest(user=user, company=company):
					self.assertEqual(self.answer(device, f"{DETAILS}.get_valuation_rate", args)["valuation_rate"], RATE[abbr])
					gas = self.answer(device, f"{DETAILS}.get_valuation_rate", {"item_code": "Zt Gas", "company": company})
					self.assertEqual(gas["valuation_rate"], GAS_RATE.get(company, 0))
		# no stock here: not the item master's typed rate, and not another company's
		self.assertEqual(get_item_details._get_valuation_rate("Zt Jaggery", A, "Hostel Store - SUA")["valuation_rate"], 0)
		self.assertEqual(get_item_details._get_valuation_rate("Rice", A, "Hostel Store - SUB")["valuation_rate"], 0)

	def test_another_companys_prices_are_not_reachable(self):
		other = frappe.db.get_value("Item Price", {"price_list": "Zt Buy SUB"})
		for user, device in self.people(A):
			with self.subTest(user=user):
				rows = self.answer(device, "frappe.client.get_list", {"doctype": "Item Price", "fields": ["price_list"], "limit_page_length": 0})
				self.assertEqual({r["price_list"] for r in rows}, {"Zt Buy SUA", "Zt Common"})
				shown = self.answer(device, "erpnext.stock.doctype.item.item.get_item_prices", {"item_code": "Rice"})
				self.assertEqual({r["price_list"] for r in shown["prices"]}, {"Zt Buy SUA", "Zt Common"})
				self.assertGreaterEqual(device.call("get", f"/api/resource/Item%20Price/{other}").status_code, 400)
				self.assertGreaterEqual(self.post(device, "frappe.client.get", {"doctype": "Item Price", "name": other})[0], 400)
				for price_list in ("Zt Buy SUB", "Zt Unassigned"):
					ctx = {"item_code": "Rice", "company": A, "doctype": "Purchase Order", "currency": "INR", "price_list": price_list}
					self.assertGreaterEqual(self.post(device, f"{DETAILS}.get_item_details", {"ctx": json.dumps(ctx)})[0], 400)
		lists = self.answer(self.device(A), "frappe.client.get_list", {"doctype": "Price List", "filters": {"buying": 1}})
		self.assertEqual({r["name"] for r in lists}, {"Zt Buy SUA", "Zt Common"})

	def test_party_defaults_take_the_companys_list(self):
		device = self.device(A)
		for company in (A, B, C):
			device.switch(company)
			out = self.answer(
				device, "erpnext.accounts.party.get_party_details",
				{"party": "General Supplier", "party_type": "Supplier", "company": company, "doctype": "Purchase Invoice"},
			)  # fmt: skip
			self.assertEqual(out["buying_price_list"], LISTS[company])

	def test_saved_orders_carry_this_companys_list_and_rates(self):
		device = self.device(A)
		for company in (A, B, C):
			device.switch(company)
			doc = {
				"doctype": "Purchase Order", "company": company, "supplier": "General Supplier", "schedule_date": today(),
				"items": [{"item_code": "Rice", "qty": 1, "warehouse": f"Hostel Store - {UNITS[company]}"}],
			}  # fmt: skip
			with self.subTest(company=company):
				saved = self.answer(device, "frappe.client.insert", {"doc": doc})
				self.assertEqual(saved["buying_price_list"], LISTS[company])
				self.assertEqual(saved["items"][0]["rate"], PRICE[LISTS[company]])
				self.assertEqual(saved["items"][0]["last_purchase_rate"], RICE_RATE[company])
				self.assert_only(company, saved, "order")
		device.switch(A)
		wrong = {**doc, "company": A, "buying_price_list": "Zt Buy SUB", "items": [{"item_code": "Rice", "qty": 1, "warehouse": "Hostel Store - SUA"}]}
		self.assertGreaterEqual(self.post(device, "frappe.client.insert", {"doc": wrong})[0], 400)

	def test_a_purchase_never_writes_its_rate_into_a_shared_list(self):
		device = self.device(C)
		old = frappe.db.get_single_value("Stock Settings", "update_existing_price_list_rate")
		frappe.db.set_single_value("Stock Settings", {"update_existing_price_list_rate": 1, "auto_insert_price_list_rate_if_missing": 1})
		frappe.db.commit()
		self.addCleanup(frappe.db.commit)
		self.addCleanup(frappe.db.set_single_value, "Stock Settings", "update_existing_price_list_rate", old)
		self.details(device, C, rate=31, price_list_rate=31)
		self.details(device, C, "Zt Jaggery", rate=31, price_list_rate=31)
		frappe.db.rollback()
		self.assertEqual(frappe.get_all("Item Price", {"price_list": "Zt Common"}, pluck="price_list_rate"), [PRICE["Zt Common"]])

	def test_the_item_form_shows_this_companys_rate(self):
		stored = frappe.db.get_value("Item", "Rice", "last_purchase_rate")
		for user, device in self.people(A):
			for company in (A, B, C, A):
				device.switch(company)
				with self.subTest(user=user, company=company):
					form = device.call("get", "/api/method/frappe.desk.form.load.getdoc?doctype=Item&name=Rice").json["docs"][0]
					self.assertEqual(form["last_purchase_rate"], RICE_RATE[company])
					args = {"doctype": "Item", "filters": "Rice", "fieldname": "last_purchase_rate"}
					self.assertEqual(self.answer(device, "frappe.client.get_value", args)["last_purchase_rate"], 0)
					rows = device.call("get", '/api/resource/Item?fields=["name","last_purchase_rate"]&limit_page_length=0').json["data"]
					self.assertEqual({r["last_purchase_rate"] for r in rows}, {0})
		device = self.device(A)
		form = device.call("get", "/api/method/frappe.desk.form.load.getdoc?doctype=Item&name=Rice").json["docs"][0]
		self.answer(device, "frappe.desk.form.save.savedocs", {"doc": json.dumps(form), "action": "Save"})
		frappe.db.rollback()
		self.assertEqual(frappe.db.get_value("Item", "Rice", "last_purchase_rate"), stored)

	def test_the_item_masters_own_rates_stay_with_the_system_manager(self):
		frappe.db.set_value("Item", "Rice", {"valuation_rate": 41, "standard_rate": 42})
		frappe.db.commit()
		self.addCleanup(frappe.db.commit)
		self.addCleanup(frappe.db.set_value, "Item", "Rice", {"valuation_rate": 0, "standard_rate": 0})
		get = "/api/method/frappe.desk.form.load.getdoc?doctype=Item&name=Rice"
		rows = '/api/resource/Item?fields=["name","valuation_rate","standard_rate"]&filters=[["name","=","Rice"]]'
		for user, device in self.people(A):
			seen = (41, 42) if user == "Administrator" else (0, 0)
			with self.subTest(user=user):
				form = device.call("get", get).json["docs"][0]
				self.assertEqual((form["valuation_rate"], form["standard_rate"]), seen)
				row = device.call("get", rows).json["data"][0]
				self.assertEqual((row["valuation_rate"], row["standard_rate"]), seen)
				self.answer(device, "frappe.desk.form.save.savedocs", {"doc": json.dumps(form), "action": "Save"})
				frappe.db.rollback()
				self.assertEqual(frappe.db.get_value("Item", "Rice", ["valuation_rate", "standard_rate"]), (41, 42))
		device = self.device(A)
		refused = [
			("frappe.client.get_list", {"doctype": "Item", "order_by": "last_purchase_rate desc"}),
			("frappe.client.get_list", {"doctype": "Item", "filters": [["last_purchase_rate", ">", 50]]}),
			("frappe.client.get_count", {"doctype": "Item", "filters": {"valuation_rate": 41}}),
			("frappe.desk.reportview.get", {"doctype": "Item", "fields": ["`tabItem`.`name`"], "group_by": "`tabItem`.`standard_rate`"}),
			("frappe.desk.reportview.export_query", {"doctype": "Item", "fields": ["`tabItem`.`last_purchase_rate`"], "file_format_type": "CSV"}),
		]
		for method, args in refused:
			with self.subTest(method=method, args=args):
				self.assertGreaterEqual(self.post(device, method, args)[0], 400)
		self.answer(device, "frappe.client.get_list", {"doctype": "Item", "order_by": "item_name"})

	def test_linked_counts_follow_the_company(self):
		device = self.device(A)
		for company, invoices in ((A, 2), (B, 1), (C, 1)):  # A's second Rice invoice is the cancelled one
			device.switch(company)
			args = {"doctype": "Item", "name": "Rice", "items": ["Purchase Invoice"]}
			found = self.answer(device, "frappe.desk.notifications.get_open_count", args)
			links = found["count"]["external_links_found"] + found["count"]["internal_links_found"]
			self.assertEqual([link["count"] for link in links], [invoices], (company, links))

	def test_a_user_who_may_not_see_purchases_gets_no_rate(self):
		context = company_context.Context(A, "work")
		with patch.object(pricing.item_module, "get_last_purchase_details") as lookup:
			with patch.object(frappe, "has_permission", return_value=False):
				self.assertEqual(surfaces.own_last_rate("Rice", context), 0)
		lookup.assert_not_called()

	def test_nothing_is_mapped_from_another_companys_document(self):
		orders = {company: pricing_data.order(company) for company in (A, B)}
		bills = {company: frappe.db.get_value("Purchase Invoice", {"company": company, "docstatus": 1}) for company in (A, B)}
		frappe.db.commit()

		def calls(company):
			order, bill = orders[company].name, bills[company]
			mapper = f"{PO}.make_purchase_receipt"
			return [
				(mapper, {"source_name": order}),
				("frappe.model.mapper.make_mapped_doc", {"method": mapper, "source_name": order}),
				("frappe.model.mapper.make_mapped_doc", {"method": f"{PO}.make_purchase_invoice", "source_name": order}),
				("frappe.model.mapper.map_docs", {"method": mapper, "source_names": json.dumps([order]), "target_doc": json.dumps({"doctype": "Purchase Receipt", "company": A})}),
				("erpnext.accounts.doctype.payment_entry.payment_entry.get_payment_entry", {"dt": "Purchase Order", "dn": order}),
				("frappe.model.mapper.make_mapped_doc", {"method": "erpnext.accounts.doctype.purchase_invoice.purchase_invoice.make_debit_note", "source_name": bill}),
				("frappe.desk.notifications.get_open_count", {"doctype": "Purchase Order", "name": order}),
			]  # fmt: skip

		for user, device in self.people(A):
			for (method, theirs), (_m, ours) in zip(calls(B), calls(A), strict=True):
				with self.subTest(user=user, method=method):
					status, body = self.post(device, method, theirs)
					self.assertGreaterEqual(status, 400, str(body)[:300])
					status, body = self.post(device, method, ours)
					if "make_debit_note" not in str(ours):  # a paid bill may have its own reason to refuse a return
						self.assertEqual(status, 200, (method, self.error, str(body)[:600]))
					self.assert_only(A, body, method)

	def test_typed_text_is_not_a_record_name(self):
		device = self.device(A)
		self.details(device, A, description="Hostel Store - SUB")
		ctx = {"doctype": "Purchase Order", "company": A, "items": [{"doctype": "Purchase Order Item", "description": "Hostel Store - SUB"}]}
		self.details(device, A, terms="Kitchen Expense - SUB")
		status, body = self.post(device, f"{DETAILS}.apply_price_list", {"ctx": json.dumps({**ctx, "price_list": "Zt Buy SUA"})})
		self.assertNotIn("Wrong Company", json.dumps(body))
		ctx["items"][0] = {"doctype": "Purchase Order Item", "warehouse": "Hostel Store - SUB"}
		self.assertGreaterEqual(self.post(device, f"{DETAILS}.apply_price_list", {"ctx": json.dumps(ctx)})[0], 400)

	def test_stock_quantity_checks_the_warehouse_it_is_given(self):
		method = "erpnext.stock.utils.get_latest_stock_qty"
		group = {company: frappe.db.get_value("Warehouse", {"company": company, "is_group": 1}) for company in (A, B)}
		for user, device in self.people(A):
			with self.subTest(user=user):
				self.assertEqual(self.answer(device, method, {"item_code": "Rice", "warehouse": "Hostel Store - SUA"}), 250)
				self.assertEqual(self.answer(device, method, {"item_code": "Rice", "warehouse": group[A]}), 250)
				self.assertEqual(self.answer(device, "zohra_trust.api.stock.get_latest_stock_qty", {"item_code": "Rice"}), 250)
				for warehouse in ("Hostel Store - SUB", group[B]):
					for path in (method, "zohra_trust.api.stock.get_latest_stock_qty"):
						self.assertGreaterEqual(self.post(device, path, {"item_code": "Rice", "warehouse": warehouse})[0], 400)
		permission = frappe.get_doc({"doctype": "User Permission", "user": USER, "allow": "Warehouse", "for_value": "Pantry - SUA"}).insert()
		frappe.db.commit()
		self.addCleanup(frappe.db.commit)
		self.addCleanup(permission.delete)
		device = self.device(A)
		self.assertFalse(self.answer(device, method, {"item_code": "Rice"}))

	def test_consumption_copies_only_this_units_previous_day(self):
		device = self.device(A)
		made = []
		for company, date in ((A, "2026-05-01"), (B, "2026-05-02")):
			device.switch(company)
			qty = 3 if company == A else 7
			doc = self.answer(device, "frappe.client.insert", {"doc": {"doctype": "Material Consumption", "company": company, "posting_date": date, "items": [{"item_code": "Rice", "qty": qty}]}})
			self.assertEqual(doc["warehouse"], f"Hostel Store - {UNITS[company]}")
			made.append((company, self.answer(device, "frappe.client.submit", {"doc": doc})))
		copy = "zohra_trust.api.material_consumption.copy_yesterday"
		for company, expected in ((A, [3]), (B, [7]), (C, []), (A, [3])):
			device.switch(company)
			rows = self.answer(device, copy, {"company": company, "posting_date": "2026-05-03"})
			self.assertEqual([r["qty"] for r in rows], expected, company)
		stock = "erpnext.stock.utils.get_latest_stock_qty"
		self.assertEqual(self.answer(device, stock, {"item_code": "Rice"}), 247)
		for company, doc in made:
			device.switch(company)
			self.answer(device, "frappe.client.cancel", {"doctype": doc["doctype"], "name": doc["name"]})
		device.switch(A)
		self.assertEqual(self.answer(device, stock, {"item_code": "Rice"}), 250)

	def test_a_profile_cannot_take_another_companys_list(self):
		frappe.db.rollback()
		for price_list in ("Zt Buy SUB", "Zt Unassigned"):
			profile = frappe.get_doc("Trust Unit Profile", A)
			profile.unit_buying_price_list = price_list
			self.assertRaises(frappe.ValidationError, profile.save)

	def test_no_choice_and_stale_tabs(self):
		device = self.device()
		ctx = {"ctx": json.dumps({"item_code": "Rice", "company": A, "doctype": "Purchase Order", "currency": "INR"})}
		self.assertGreaterEqual(self.post(device, f"{DETAILS}.get_item_details", ctx)[0], 400)
		rows = self.post(device, "frappe.client.get_list", {"doctype": "Item Price"})[1].get("message")
		self.assertFalse(rows)
		device.switch(A)
		old = device.revision
		device.switch(B)
		self.assertEqual(device.call("post", f"/api/method/{DETAILS}.get_item_details", revision=old, json=ctx).status_code, 409)
