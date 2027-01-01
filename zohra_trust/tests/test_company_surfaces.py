"""ERPNext's own screens and methods, over real HTTP, with three units (Phase 3A).

Each call is what a desk screen sends. A unit's answer must never name or count another unit.
"""

import json
from unittest.mock import patch

import frappe
from frappe.auth import CookieManager, LoginManager
from frappe.tests.utils import FrappeTestCase
from frappe.utils import set_request, today

from zohra_trust.tests import surface_data
from zohra_trust.tests.surface_data import RICE, SPENT, UNITS
from zohra_trust.tests.test_company_session import Device
from zohra_trust.utils import surfaces
from zohra_trust.utils.ownership import company_field

A, B, C = UNITS
USER = "zt-surfaces@example.com"
ROLES = ("Accounts User", "Accounts Manager", "Stock User", "Stock Manager", "Item Manager", "Purchase User", "Store", "Data Entry", "Principal")

TREE = "erpnext.accounts.utils.get_children"
WAREHOUSES = "erpnext.stock.doctype.warehouse.warehouse.get_children"
SEARCH = "frappe.desk.search.search_link"
DETAILS = "erpnext.stock.get_item_details"


def others(company):
	"""What must not appear in an answer given to `company`."""
	return [mark for name, abbr in UNITS.items() if name != company for mark in (name, f" - {abbr}")]


def administrator():
	"""A real Administrator session, without knowing or changing that password."""
	with patch.object(frappe.local, "request", None, create=True):
		set_request(path="/")
		frappe.local.cookie_manager = CookieManager()
		frappe.local.login_manager = LoginManager()
		frappe.local.login_manager.login_as("Administrator")
		sid = frappe.session.sid
		frappe.db.commit()
	frappe.set_user("Administrator")
	device = Device()
	device.client.set_cookie("sid", sid)
	return device


def balance_calls(company):
	abbr = UNITS[company]
	account = f"Kitchen Expense - {abbr}"
	warehouse = f"Hostel Store - {abbr}"
	rows = [{"value": account, "account_currency": "INR"}]
	return [
		("erpnext.accounts.utils.get_account_balances", {"accounts": rows, "company": company}),
		("erpnext.accounts.utils.get_account_balances_coa", {"company": company}),
		("erpnext.stock.utils.get_stock_balance", {"item_code": "Rice", "warehouse": warehouse}),
		("erpnext.stock.utils.get_latest_stock_qty", {"item_code": "Rice", "warehouse": warehouse}),
		(f"{DETAILS}.get_bin_details", {"item_code": "Rice", "warehouse": warehouse}),
		(f"{DETAILS}.get_projected_qty", {"item_code": "Rice", "warehouse": warehouse}),
	]


def setup_reads(company):
	"""Calls that ask for `company` by name or through one of its records."""
	abbr = UNITS[company]
	root = f"Application of Funds (Assets) - {abbr}"
	store = f"Hostel Store - {abbr}"
	return [
		(TREE, {"doctype": "Account", "parent": "Accounts", "company": company, "is_root": True}),
		(TREE, {"doctype": "Account", "parent": root, "company": company}),
		(TREE, {"doctype": "Cost Center", "parent": "Cost Centers", "company": company, "is_root": True}),
		(WAREHOUSES, {"doctype": "Warehouse", "company": company, "is_root": True}),
		("frappe.desk.treeview.get_all_nodes", {"doctype": "Account", "label": "Accounts", "parent": "Accounts", "tree_method": TREE, "company": company, "is_root": True}),
		("erpnext.stock.doctype.stock_entry.stock_entry.get_warehouse_details", {"args": json.dumps({"item_code": "Rice", "warehouse": store, "company": company})}),
		(f"{DETAILS}.get_item_details", {"ctx": json.dumps({"item_code": "Rice", "company": company, "doctype": "Purchase Invoice", "currency": "INR"})}),
		("erpnext.accounts.doctype.journal_entry.journal_entry.get_default_bank_cash_account", {"company": company, "account_type": "Cash"}),
		("erpnext.accounts.utils.get_company_default", {"company": company, "fieldname": "default_payable_account"}),
		("erpnext.accounts.party.get_party_details", {"party": "General Supplier", "party_type": "Supplier", "company": company}),
		*balance_calls(company),
	]


class TestCompanySurfaces(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.before = surface_data.build()
		cls.password = frappe.generate_hash(length=24)
		if not frappe.db.exists("User", USER):
			frappe.get_doc(
				{"doctype": "User", "email": USER, "first_name": "Zt Surfaces", "send_welcome_email": 0, "new_password": cls.password,
				 "roles": [{"role": r} for r in ROLES]}
			).insert()
		frappe.utils.password.update_password(USER, cls.password)
		frappe.db.commit()

	@classmethod
	def tearDownClass(cls):
		frappe.set_user("Administrator")
		frappe.delete_doc("User", USER, force=True, ignore_permissions=True)
		surface_data.remove(cls.before)
		super().tearDownClass()

	def device(self, company=None, user=USER):
		if user == "Administrator":
			device = administrator()
		else:
			device = Device()
			self.assertEqual(device.login(user, self.password), 200)
		if company:
			self.assertEqual(device.switch(company).status_code, 200)
		return device

	def devices(self, company):
		return [(user, self.device(company, user)) for user in (USER, "Administrator")]

	def post(self, device, method, args):
		response = device.call("post", f"/api/method/{method}", json=args)
		body = response.json or {}
		return response.status_code, {k: body[k] for k in ("message", "docs", "data") if k in body}

	def answer(self, device, method, args):
		status, body = self.post(device, method, args)
		self.assertEqual(status, 200, (method, args, status, str(body)[:500]))
		return body.get("message")

	def assert_only(self, company, body, what):
		text = json.dumps(body)
		for mark in others(company):
			self.assertNotIn(mark, text, what)

	def test_own_unit_answers(self):
		for user, device in self.devices(A):
			for method, args in setup_reads(A):
				status, body = self.post(device, method, args)
				with self.subTest(user=user, method=method):
					self.assertEqual(status, 200, str(body)[:500])
					self.assert_only(A, body, (method, args))

	def test_another_unit_is_refused(self):
		for user, device in self.devices(A):
			for method, args in setup_reads(B):
				status, body = self.post(device, method, args)
				with self.subTest(user=user, method=method, args=str(args)[:80]):
					self.assertGreaterEqual(status, 400, str(body)[:300])

	def test_no_choice_is_refused(self):
		device = self.device()
		for method, args in setup_reads(A):
			status, body = self.post(device, method, args)
			with self.subTest(method=method):
				if status == 200:
					self.assertFalse(body.get("message"), (method, str(body)[:300]))

	def test_switching_round_three_units_gives_each_its_own_figures(self):
		device = self.device()
		for company in (A, B, C, A):
			self.assertEqual(device.switch(company).status_code, 200)
			abbr = UNITS[company]
			with self.subTest(company=company):
				self.assertEqual(self.answer(device, "erpnext.stock.utils.get_latest_stock_qty", {"item_code": "Rice"}), RICE[abbr])
				shown = self.answer(device, "erpnext.stock.dashboard.item_dashboard.get_data", {"item_code": "Rice"})
				self.assertEqual({(r["warehouse"], r["actual_qty"]) for r in shown}, {(f"Hostel Store - {abbr}", RICE[abbr])})
				rows = self.answer(device, "erpnext.accounts.utils.get_account_balances_coa", {"company": company})
				balances = {r["value"]: r["balance"] for r in rows}
				self.assertEqual(balances[f"Kitchen Expense - {abbr}"], SPENT[abbr])
				self.assert_only(company, rows, "balances")
				for doctype in ("Account", "Warehouse", "Cost Center", "Bank Account", "Bin", "Item Default", "Mode of Payment Account", "Party Account"):
					extra = {"parent": "Item" if doctype == "Item Default" else "Supplier" if doctype == "Party Account" else "Mode of Payment"} if doctype.endswith(("Default", " Account")) and doctype not in ("Bank Account",) else {}
					found = self.answer(device, "frappe.client.get_list", {"doctype": doctype, "fields": ["*"], "limit_page_length": 0, **extra})
					self.assertTrue(found, doctype)
					self.assert_only(company, found, doctype)

	def test_link_searches(self):
		for user, device in self.devices(A):
			for doctype in ("Account", "Warehouse", "Cost Center", "Bank Account"):
				found = self.answer(device, SEARCH, {"doctype": doctype, "txt": "", "page_length": 500})
				with self.subTest(user=user, doctype=doctype):
					self.assertTrue(found)
					self.assert_only(A, found, doctype)
			found = self.answer(
				device, SEARCH,
				{"doctype": "Warehouse", "txt": "", "query": "erpnext.controllers.queries.warehouse_query",
				 "filters": [["Bin", "item_code", "=", "Rice"]], "page_length": 500},
			)  # fmt: skip
			with self.subTest(user=user, query="warehouse_query"):
				self.assertTrue(found)
				self.assert_only(A, found, "warehouse_query")

	def test_shared_records_carry_only_this_units_rows(self):
		for user, device in self.devices(B):
			for doctype, name in (("Item", "Rice"), ("Supplier", "General Supplier"), ("Mode of Payment", "Cash")):
				with self.subTest(user=user, doctype=doctype):
					form = device.call("get", f"/api/method/frappe.desk.form.load.getdoc?doctype={doctype}&name={name}").json
					self.assert_only(B, form["docs"], "getdoc")
					self.assert_only(B, form["docinfo"]["versions"], "history")
					info = self.answer(device, "frappe.desk.form.load.get_docinfo", {"doctype": doctype, "name": name})
					self.assert_only(B, info, "docinfo")
					self.assertIn(" - SUB", json.dumps(form["docs"]))
					self.assert_only(B, self.answer(device, "frappe.client.get", {"doctype": doctype, "name": name}), "client.get")
					self.assert_only(B, device.call("get", f"/api/resource/{doctype}/{name}").json["data"], "resource")

	def test_saving_a_shared_record_keeps_the_other_units_rows(self):
		for user, device in self.devices(B):
			if user == USER:
				doctype, name = "Item", "Rice"
			else:
				doctype, name = "Supplier", "General Supplier"
			with self.subTest(user=user, doctype=doctype):
				table = "item_defaults" if doctype == "Item" else "accounts"
				stored = lambda: sorted((r.company, r.get("default_warehouse") or r.get("account") or "") for r in frappe.get_doc(doctype, name).get(table))  # noqa: E731
				frappe.db.rollback()
				before = stored()
				form = device.call("get", f"/api/method/frappe.desk.form.load.getdoc?doctype={doctype}&name={name}").json["docs"][0]
				if doctype == "Item":
					next(r for r in form[table] if r["company"] == B)["default_warehouse"] = "Hostel Store - SUB"
				else:
					form["website"] = "https://example.invalid"
				status, body = self.post(device, "frappe.desk.form.save.savedocs", {"doc": json.dumps(form), "action": "Save"})
				self.assertEqual(status, 200, str(body)[:600])
				self.assert_only(B, body, "savedocs answer")
				frappe.db.rollback()
				after = stored()
				self.assertEqual([r for r in after if r[0] != B], [r for r in before if r[0] != B])

	def test_counts_on_a_shared_record_are_this_units(self):
		device = self.device(A)
		found = self.answer(device, "frappe.desk.notifications.get_open_count", {"doctype": "Item", "name": "Rice", "items": ["Stock Entry"]})
		self.assertEqual([d["count"] for d in found["count"]["external_links_found"]], [1])

	def test_every_shared_master_with_company_rows_is_covered(self):
		found = {}
		for doctype in frappe.get_all("DocType", filters={"istable": 0, "issingle": 0, "is_virtual": 0}, pluck="name"):
			if company_field(doctype):
				continue
			for df in frappe.get_meta(doctype).get_table_fields():
				if df.options in surfaces.ROW_TABLES:
					found[doctype] = df.options
		self.assertEqual(set(found), set(surfaces.SHARED_MASTERS))
		self.assertLessEqual(set(surfaces.SHARED_MASTERS), set(frappe.get_hooks("extend_doctype_class")))

	def test_tree_additions_stay_in_the_unit(self):
		def calls(company, parent_of):
			abbr = UNITS[parent_of]
			center = frappe.db.get_value("Cost Center", {"company": parent_of, "is_group": 1})
			account = frappe.db.get_value("Account", f"Kitchen Expense - {abbr}", "parent_account")
			group = frappe.db.get_value("Warehouse", {"company": parent_of, "is_group": 1})
			shared = {"company": company, "is_root": "false", "is_group": 0}
			return [
				("erpnext.accounts.utils.add_ac", {**shared, "doctype": "Account", "account_name": "Zt Head", "parent": account}),
				("erpnext.accounts.utils.add_cc", {**shared, "doctype": "Cost Center", "cost_center_name": "Zt Centre", "parent": center, "parent_cost_center": center}),
				("erpnext.stock.doctype.warehouse.warehouse.add_node", {**shared, "doctype": "Warehouse", "warehouse_name": "Zt Room", "parent": group}),
			]

		device = self.device(A)
		for company, parent_of in ((B, B), (A, B), (B, A)):
			for method, args in calls(company, parent_of):
				with self.subTest(method=method, company=company, parent_of=parent_of):
					self.assertGreaterEqual(self.post(device, method, args)[0], 400)
		for method, args in calls(A, A):
			with self.subTest(method=method):
				self.answer(device, method, args)
		frappe.db.rollback()
		for doctype, name in (("Account", "Zt Head"), ("Cost Center", "Zt Centre"), ("Warehouse", "Zt Room")):
			self.assertTrue(frappe.db.exists(doctype, f"{name} - SUA"))
			self.assertFalse(frappe.db.exists(doctype, f"{name} - SUB"))

	def test_our_entries_take_this_units_accounts_and_store(self):
		device = self.device(B)

		def submit(values):
			doc = self.answer(device, "frappe.client.insert", {"doc": {"company": B, "posting_date": today(), **values}})
			return self.answer(device, "frappe.client.submit", {"doc": doc})

		spent = submit({"doctype": "Cash Bank Voucher", "voucher_type": "Payment", "mode": "Cash", "account_head": "Kitchen Expense - SUB", "amount": 10})
		eaten = submit({"doctype": "Material Consumption", "items": [{"item_code": "Rice", "qty": 5}]})
		frappe.db.rollback()
		self.assertIn("Cash - SUB", frappe.get_all("Journal Entry Account", {"parent": spent["journal_entry"]}, pluck="account"))
		self.assertEqual(eaten["warehouse"], "Hostel Store - SUB")
		self.assertEqual(frappe.get_all("Stock Entry Detail", {"parent": eaten["stock_entry"]}, pluck="s_warehouse"), ["Hostel Store - SUB"])
		for doc in (spent, eaten):  # the other tests count these figures
			self.answer(device, "frappe.client.cancel", {"doctype": doc["doctype"], "name": doc["name"]})
		for values in (
			{"doctype": "Cash Bank Voucher", "voucher_type": "Payment", "mode": "Cash", "account_head": "Kitchen Expense - SUA", "amount": 10},
			{"doctype": "Material Consumption", "warehouse": "Hostel Store - SUA", "items": [{"item_code": "Rice", "qty": 1}]},
		):
			status, body = self.post(device, "frappe.client.insert", {"doc": {"company": B, "posting_date": "2026-05-03", **values}})
			if status == 200:  # a wrong store is replaced by the unit's own
				self.assertEqual(body["message"]["warehouse"], "Hostel Store - SUB")
			else:
				self.assertEqual(values["doctype"], "Cash Bank Voucher", body)

	def test_settings_rows_read_every_other_way(self):
		for user, device in self.devices(A):
			with self.subTest(user=user):
				rows = device.call("get", "/api/resource/Item%20Default?parent=Item&fields=%5B%22company%22%5D&limit_page_length=0")
				self.assertEqual(rows.status_code, 200, rows.json)
				self.assertEqual({r["company"] for r in rows.json["data"]}, {A})
				args = {"doctype": "Item Default", "parent": "Item", "filters": {"parent": "Rice", "company": B}, "fieldname": "default_warehouse"}
				self.assert_only(A, self.answer(device, "frappe.client.get_value", args), "get_value")
				other = frappe.db.get_value("Item Default", {"parent": "Rice", "company": B})
				status, body = self.post(device, "frappe.client.get", {"doctype": "Item Default", "name": other, "parent": "Item"})
				self.assertGreaterEqual(status, 400, body)

	def test_a_stale_tab_is_refused(self):
		device = self.device(A)
		old = device.revision
		device.switch(B)
		status = device.call("post", f"/api/method/{WAREHOUSES}", revision=old, json={"doctype": "Warehouse", "company": A}).status_code
		self.assertEqual(status, 409)

	def test_setup_only_unit_has_trees_but_no_figures(self):
		frappe.delete_doc("Trust Unit Profile", C, force=True, ignore_permissions=True)
		frappe.db.commit()
		self.addCleanup(self.restore_profile)
		device = self.device(C, "Administrator")
		self.assertTrue(self.answer(device, TREE, {"doctype": "Account", "parent": "Accounts", "company": C, "is_root": True}))
		self.assertTrue(self.answer(device, WAREHOUSES, {"doctype": "Warehouse", "company": C, "is_root": True}))
		for method, args in balance_calls(C):
			if method.endswith("_coa"):
				self.assertFalse([r for r in self.answer(device, method, args) if r["balance"]])
				continue
			with self.subTest(method=method):
				self.assertGreaterEqual(self.post(device, method, args)[0], 400)

	def restore_profile(self):
		frappe.get_doc({"doctype": "Trust Unit Profile", "company": C, "unit_type": "School"}).insert()
		frappe.db.commit()
