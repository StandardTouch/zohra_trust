"""Company mode over real HTTP: login, session, selection, headers, other devices, token callers.

The server runs in another thread with its own database connection, so fixtures are committed
here and removed again afterwards.
"""

from unittest.mock import patch
from urllib.parse import quote

import frappe
from frappe.tests.test_api import make_request
from frappe.tests.utils import FrappeTestCase
from frappe.utils import get_test_client

from zohra_trust.setup.create_unit import create_company

A, B, GROUP, PLAIN = "Http Unit A", "Http Unit B", "Http Group", "Http Unrelated"
ABBR = {A: "HUA", B: "HUB", GROUP: "HGR", PLAIN: "HPL"}
USER, VIEWER, ADMIN = "zt-http-user@example.com", "zt-http-viewer@example.com", "zt-http-admin@example.com"
ROLES = {USER: ["Accounts User", "Accounts Manager", "Stock User"], VIEWER: ["Stock User"], ADMIN: ["System Manager", "Accounts Manager", "Stock User"]}


def profile(company, add=True):
	if not add:
		frappe.delete_doc("Trust Unit Profile", company, force=True, ignore_permissions=True)
	elif not frappe.db.exists("Trust Unit Profile", company):
		frappe.get_doc({"doctype": "Trust Unit Profile", "company": company, "unit_type": "School"}).insert()
	frappe.db.commit()


class Device:
	"""One browser: its own cookies, so its own login session."""

	def __init__(self):
		self.client = get_test_client()
		self.revision = None  # what this browser last heard, as the desk keeps it

	def call(self, verb, path, company=None, revision=None, headers=None, **kwargs):
		headers = dict(headers or {})
		if revision is None and verb != "get":
			revision = self.revision
		if company:
			headers["X-Zohra-Company"] = quote(company)
		if revision:
			headers["X-Zohra-Revision"] = revision
		return make_request(target=getattr(self.client, verb), args=(path,), kwargs={"headers": headers, **kwargs}, site=frappe.local.site)

	def login(self, user, password):
		return self.call("post", "/api/method/login", json={"usr": user, "pwd": password}).status_code

	def state(self):
		return self.call("get", "/api/method/zohra_trust.api.company.state").json["message"]

	def switch(self, company, revision=None, **kwargs):
		revision = self.state()["revision"] if revision is None else revision
		response = self.call("post", "/api/method/zohra_trust.api.company.switch", json={"company": company, "revision": revision}, **kwargs)
		if response.status_code == 200:
			self.revision = response.json["message"]["revision"]
		return response

	def companies(self, doctype="Warehouse", field="company", **kwargs):
		response = self.call("get", f"/api/resource/{quote(doctype)}?fields=%5B%22{field}%22%5D&limit_page_length=0", **kwargs)
		assert response.status_code == 200, (response.status_code, response.json)
		return {row[field] for row in response.json["data"]}


class TestCompanySession(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.password = frappe.generate_hash(length=24)
		for company, abbr in ABBR.items():
			create_company(company, abbr)
		frappe.db.set_value("Company", GROUP, "is_group", 1)
		for company in (A, B):
			profile(company)
		for user, roles in ROLES.items():
			if not frappe.db.exists("User", user):
				frappe.get_doc(
					{"doctype": "User", "email": user, "first_name": "Zt Http", "send_welcome_email": 0, "new_password": cls.password,
					 "roles": [{"role": r} for r in roles]}
				).insert()
			else:
				frappe.utils.password.update_password(user, cls.password)
		frappe.db.commit()

	@classmethod
	def tearDownClass(cls):
		frappe.set_user("Administrator")
		for company in (A, B):
			profile(company, add=False)
		for user in ROLES:
			frappe.delete_doc("User", user, force=True, ignore_permissions=True)
		for company in ABBR:
			frappe.delete_doc("Company", company, force=True, ignore_permissions=True)
		frappe.db.commit()
		super().tearDownClass()

	def device(self, company=None, user=USER):
		device = Device()
		self.assertEqual(device.login(user, self.password), 200)
		if company:
			self.assertEqual(device.switch(company).status_code, 200)
		return device

	def assert_refused(self, response, text=None, status=None):
		self.assertGreaterEqual(response.status_code, 400, response.json)
		if status:
			self.assertEqual(response.status_code, status, response.json)
		if text:
			self.assertIn(text, str(response.json))

	def test_zt04_a_new_login_sees_nothing_until_it_chooses(self):
		device = self.device()
		state = device.state()
		self.assertIsNone(state["company"])
		self.assertTrue({A, B} <= {u["name"] for u in state["units"]})
		self.assertNotIn("setup", state)
		self.assertEqual(device.companies(), set())
		self.assertEqual(device.companies("Account"), set())
		self.assert_refused(device.call("get", "/api/resource/Warehouse/Stores%20-%20HUA"), status=403)
		device.switch(A)
		self.assertEqual(device.companies(), {A})

	def test_zt05_refresh_keeps_the_choice_and_headers_are_only_checked(self):
		device = self.device(A)
		state = device.state()
		self.assertEqual((state["company"], state["mode"]), (A, "work"))
		self.assertEqual(device.companies(), {A})  # no header at all
		self.assertEqual(device.companies(company=A, revision=state["revision"]), {A})
		for wrong in (B, "No Such Company"):
			self.assert_refused(device.call("get", "/api/resource/Warehouse", company=wrong), "CompanyChanged", 409)
		self.assert_refused(device.call("get", "/api/resource/Warehouse", company=A, revision="stale"), status=409)
		self.assertNotIn("sid", str(state))

	def test_zt06_a_group_or_unrelated_company_cannot_be_chosen(self):
		device = self.device(A)
		for company in (GROUP, PLAIN, "No Such Company"):
			self.assert_refused(device.switch(company), status=403)
		self.assertEqual(device.state()["company"], A)

	def test_zt07_one_of_two_switches_wins_and_logout_clears(self):
		device = self.device(A)
		revision = device.state()["revision"]
		self.assertEqual(device.switch(B, revision).status_code, 200)
		self.assert_refused(device.switch(A, revision), "CompanyChanged", 409)
		self.assertEqual(device.state()["company"], B)
		# switching needs a POST
		self.assert_refused(device.call("get", f"/api/method/zohra_trust.api.company.switch?company={quote(A)}"), status=403)
		device.call("post", "/api/method/logout")
		self.assertEqual(device.login(USER, self.password), 200)
		self.assertIsNone(device.state()["company"])
		self.assertEqual(device.companies(), set())

	def test_users_and_devices_are_independent(self):
		desk, phone, other = self.device(A), self.device(B), self.device(B, user=ADMIN)
		self.assertEqual((desk.companies(), phone.companies(), other.companies()), ({A}, {B}, {B}))
		self.assertFalse(frappe.db.exists("DefaultValue", {"parent": USER, "defkey": "company"}))

	def test_a_selection_that_stops_being_eligible_is_dropped(self):
		device = self.device(B)
		profile(B, add=False)
		try:
			self.assertIsNone(device.state()["company"])
			self.assertEqual(device.companies(), set())
		finally:
			profile(B)

	def test_zt09_the_other_company_cannot_be_read_or_taken(self):
		for user in (USER, ADMIN):  # ADMIN has System Manager
			device = self.device(A, user=user)
			name = "Stores%20-%20HUB"
			self.assert_refused(device.call("get", f"/api/resource/Warehouse/{name}"), "You are working in")
			self.assert_refused(device.call("get", f"/api/method/frappe.client.get?doctype=Warehouse&name={name}"), "You are working in")
			self.assert_refused(device.call("get", f"/printview?doctype=Warehouse&name={name}"))
			self.assert_refused(device.call("put", f"/api/resource/Warehouse/{name}", json={"company": A}))
			self.assert_refused(device.call("delete", f"/api/resource/Warehouse/{name}"))
			self.assert_refused(device.call("put", "/api/resource/Warehouse/Stores%20-%20HUA", json={"company": B}))
		self.assertEqual(frappe.db.get_value("Warehouse", "Stores - HUB", "company"), B)
		self.assertEqual(frappe.db.get_value("Warehouse", "Stores - HUA", "company"), A)

	def test_zt10_child_rows_of_another_company_are_rejected_without_a_trace(self):
		before = frappe.db.count("Journal Entry")
		entry = {
			"company": A,
			"posting_date": "2026-05-01",
			"accounts": [
				{"account": "Cash - HUA", "debit_in_account_currency": 10},
				{"account": "Cash - HUB", "credit_in_account_currency": 10},
			],
		}
		self.assert_refused(self.device(A).call("post", "/api/resource/Journal%20Entry", json=entry), "does not belong")
		frappe.db.rollback()
		self.assertEqual(frappe.db.count("Journal Entry"), before)

	def test_a_document_method_is_refused_for_another_company(self):
		admin = self.device(A, user=ADMIN)
		for company in (B, A):
			sent = {"doctype": "Boarding Attendance", "company": company, "month": "June", "year": 2026, "__islocal": 1}
			response = admin.call("post", "/api/method/run_doc_method", json={"docs": frappe.as_json(sent), "method": "fill_rows"})
			if company == B:
				self.assert_refused(response, "You are working in")
			else:
				self.assertNotIn("You are working in", str(response.json))

	def journal(self, **kw):
		return {
			"company": A, "posting_date": "2026-05-01",
			"accounts": [{"account": "Cash - HUA", "debit_in_account_currency": 10}, {"account": "Cash - HUA", "credit_in_account_currency": 10}], **kw,
		}  # fmt: skip

	def test_a_permission_taken_away_stops_an_open_session(self):
		device = self.device(A)
		rules = []

		def restrict(company, **kw):
			rules.append(frappe.get_doc({"doctype": "User Permission", "user": USER, "allow": "Company", "for_value": company, **kw}).insert())
			frappe.db.commit()

		try:
			# a rule for one DocType only limits that DocType, not the company worked in
			restrict(B, apply_to_all_doctypes=0, applicable_for="Journal Entry")
			self.assertEqual(device.state()["company"], A)
			restrict(B)
			self.assertIsNone(device.state()["company"])
			self.assertEqual(device.companies(), set())
			self.assert_refused(device.switch(A), status=403)
		finally:
			for rule in rules:
				rule.delete()
			frappe.db.commit()

	def test_a_browser_write_needs_the_revision_of_its_own_screen(self):
		device = self.device(A)
		first = device.revision
		before = frappe.db.count("Journal Entry")
		post = lambda revision: device.call("post", "/api/resource/Journal%20Entry", json=self.journal(), revision=revision)  # noqa: E731
		for wrong in (False, "stale", "0" * 12):
			self.assert_refused(post(wrong), "CompanyChanged", 409)
		# away and back: the same company, a new revision. The old form is still refused.
		device.switch(B)
		device.switch(A)
		self.assert_refused(post(first), "CompanyChanged", 409)
		# writes that can be queued before any document hook runs
		entry = frappe.as_json({"doctype": "Journal Entry", "__islocal": 1, **self.journal()})
		for method, body in (
			("frappe.desk.form.save.savedocs", {"doc": entry, "action": "Save"}),
			("frappe.desk.form.save.cancel", {"doctype": "Journal Entry", "name": "x"}),
			("frappe.desk.reportview.delete_items", {"doctype": "Journal Entry", "items": '["x"]'}),
			("frappe.desk.doctype.bulk_update.bulk_update.submit_cancel_or_update_docs", {"doctype": "Journal Entry", "docnames": '["x"]'}),
			("frappe.model.workflow.bulk_workflow_approval", {"doctype": "Journal Entry", "docnames": '["x"]', "action": "x"}),
			("frappe.core.doctype.data_import.data_import.form_start_import", {"data_import": "x"}),
		):
			self.assert_refused(device.call("post", f"/api/method/{method}", json=body, revision=False), "CompanyChanged", 409)
		frappe.db.rollback()
		self.assertEqual(frappe.db.count("Journal Entry"), before)
		# reads need none
		self.assertEqual(device.companies(), {A})

	def test_losing_the_stored_selection_never_opens_everything(self):
		device = self.device(A)
		frappe.clear_cache()  # ERPNext does this when a Company is saved
		self.assertEqual(device.state()["company"], A)
		frappe.cache.delete_keys("zohra_company")  # redis lost, flushed or restarted
		self.assertIsNone(device.state()["company"])
		self.assertEqual((device.companies(), device.companies("Account")), (set(), set()))

	def test_a_revoked_or_expired_session_gets_nothing(self):
		from frappe.sessions import clear_sessions, hash_sid

		device = self.device(A)
		clear_sessions(user=USER, keep_current=False, force=True)
		frappe.db.commit()
		self.assert_refused(device.call("get", "/api/resource/Warehouse"), status=403)

		device = self.device(A)
		# age the session: the cookie is read here and never printed
		hashed = hash_sid(device.client.get_cookie("sid").value)
		data = frappe.cache.hget("session", hashed)
		data["last_updated"] = "2020-01-01 00:00:00"
		frappe.cache.hset("session", hashed, data)
		frappe.db.sql("update `tabSessions` set lastupdate='2020-01-01' where sid=%s", hashed)
		frappe.db.commit()
		self.assert_refused(device.call("get", "/api/resource/Warehouse"), status=403)

	def test_an_administrator_can_create_a_company_while_working_in_another(self):
		name = "Http New Unit"
		admin = self.device(A, user=ADMIN)
		body = {"company_name": name, "abbr": "HNU", "default_currency": "INR", "country": "India"}
		try:
			response = admin.call("post", "/api/resource/Company", json=body)
			self.assertEqual(response.status_code, 200, str(response.json)[:600])
			frappe.db.rollback()
			self.assertTrue(frappe.db.exists("Account", {"company": name}))
			self.assertEqual(admin.companies("Account"), {A})
		finally:
			if frappe.db.exists("Company", name):
				frappe.delete_doc("Company", name, force=True, ignore_permissions=True)
			frappe.db.commit()

	def test_native_permissions_still_apply(self):
		device = self.device(A, user=VIEWER)
		self.assertEqual(device.companies(), {A})
		self.assert_refused(device.call("get", "/api/resource/Journal%20Entry"), status=403)

	def test_a_users_own_company_restriction_still_applies(self):
		permission = frappe.get_doc({"doctype": "User Permission", "user": USER, "allow": "Company", "for_value": A}).insert()
		frappe.db.commit()
		try:
			device = self.device(A)
			self.assert_refused(device.switch(B), status=403)
		finally:
			permission.delete()
			frappe.db.commit()

	def test_setup_mode_is_for_administrators_and_has_no_entries(self):
		self.assert_refused(self.device().switch(PLAIN), status=403)
		admin = self.device(user=ADMIN)
		self.assertIn(PLAIN, admin.state()["setup"])
		self.assertEqual(admin.switch(PLAIN).json["message"]["mode"], "setup")
		self.assertEqual(admin.companies("Account"), {PLAIN})
		entry = {"company": PLAIN, "posting_date": "2026-05-01", "accounts": []}
		self.assert_refused(admin.call("post", "/api/resource/Journal%20Entry", json=entry), status=403)

	def test_zt12_a_token_caller_names_its_company_every_time(self):
		secret = frappe.generate_hash(length=24)
		user = frappe.get_doc("User", USER)
		user.api_key, user.api_secret = frappe.generate_hash(length=16), secret
		user.save()
		frappe.db.commit()
		# Frappe's own test request patches get_request_header, so send the token under our own patch
		token = f"token {user.api_key}:{secret}"
		with patch("frappe.tests.test_api.authorization_token", token.removeprefix("token ")):
			device = Device()
			self.assertEqual(device.companies(), set())
			self.assertEqual(device.companies(company=B), {B})
			self.assert_refused(device.call("get", "/api/resource/Warehouse", company=GROUP), status=403)
