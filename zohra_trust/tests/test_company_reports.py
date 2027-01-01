"""Reports while working in a company (Phase 3B), over real HTTP, for an ordinary user and Administrator."""

import io
import json
from unittest.mock import patch
from urllib.parse import quote

import frappe
import openpyxl
from frappe.tests.utils import FrappeTestCase

from zohra_trust.tests import report_data, surface_data
from zohra_trust.tests import test_company_surfaces as surfaces_tests
from zohra_trust.tests.helpers import login_session
from zohra_trust.tests.report_data import A, B, C
from zohra_trust.tests.surface_data import UNITS
from zohra_trust.tests.test_company_session import Device
from zohra_trust.utils import company_context, reports
from zohra_trust.utils.active_company import refuse
from zohra_trust.utils.reports import SAFE_REPORTS

USER = "zt-reports@example.com"
PERIOD = {"from_date": "2026-04-01", "to_date": "2026-05-31"}
STATEMENT = {"filter_based_on": "Date Range", "period_start_date": "2026-04-01", "period_end_date": "2027-03-31", "periodicity": "Yearly"}
AGEING = {"report_date": "2026-05-31", "ageing_based_on": "Due Date", "range": "30, 60, 90, 120"}
TRENDS = {"fiscal_year": "2026-2027", "period": "Yearly", "based_on": "Item"}


def filters_for(company):
	abbr = UNITS[company]
	bank = frappe.db.get_value("Account", {"company": company, "account_type": "Bank", "is_group": 0})
	return {
		"General Ledger": {**PERIOD, "categorize_by": "Categorize by Voucher (Consolidated)"},
		"Trial Balance": {**PERIOD, "fiscal_year": "2026-2027"},
		"Trial Balance for Party": {**PERIOD, "fiscal_year": "2026-2027", "party_type": "Supplier"},
		"Balance Sheet": STATEMENT,
		"Profit and Loss Statement": STATEMENT,
		"Cash Flow": STATEMENT,
		"Bank Reconciliation Statement": {"account": bank, "report_date": "2026-05-31"},
		"Bank Clearance Summary": {**PERIOD, "account": bank},
		"Account Balance": {"report_date": "2026-05-31"},
		"Financial Ratios": {"from_fiscal_year": "2026-2027", "to_fiscal_year": "2026-2027", "periodicity": "Yearly"},
		"Budget Variance Report": {"from_fiscal_year": "2026-2027", "to_fiscal_year": "2026-2027", "period": "Yearly", "budget_against": "Cost Center"},
		"General and Payment Ledger Comparison": {"period_start_date": "2026-04-01", "period_end_date": "2026-05-31"},
		"Receipts and Payments Account": PERIOD,
		"Day Book": {**PERIOD, "detailed": 1},
		"Payment Ledger": {"period_start_date": "2026-04-01", "period_end_date": "2026-05-31"},
		"Item-wise Purchase History": {"from_date": "2026-04-01", "to_date": "2027-03-31"},
		"Billed Items To Be Received": {"posting_date": "2026-05-31"},
		"Accounts Payable": AGEING,
		"Accounts Payable Summary": AGEING,
		"Accounts Receivable": AGEING,
		"Accounts Receivable Summary": AGEING,
		"Supplier Ledger Summary": PERIOD,
		"Customer Ledger Summary": PERIOD,
		"Purchase Register": PERIOD,
		"Item-wise Purchase Register": PERIOD,
		"Purchase Order Analysis": {"from_date": "2026-04-01", "to_date": "2027-03-31"},
		"Requested Items to Order and Receive": {"from_date": "2026-04-01", "to_date": "2027-03-31"},
		"Purchase Analytics": {**PERIOD, "tree_type": "Supplier", "doc_type": "Purchase Invoice", "value_quantity": "Value", "range": "Monthly"},
		"Purchase Order Trends": TRENDS,
		"Purchase Receipt Trends": TRENDS,
		"Purchase Invoice Trends": {**TRENDS, "period_based_on": "posting_date"},
		"Received Items To Be Billed": {"posting_date": "2026-05-31"},
		"Supplier Quotation Comparison": {**PERIOD},
		"Procurement Tracker": {"from_date": "2026-04-01", "to_date": "2027-03-31"},
		"Payment Period Based On Invoice Date": {**PERIOD, "payment_type": "Outgoing", "party_type": "Supplier"},
		"Stock Ledger": PERIOD,
		"Stock Balance": PERIOD,
		"Stock Projected Qty": {},
		"Stock Ageing": {"to_date": "2026-05-31", "range": "30, 60, 90"},
		"Stock Analytics": {**PERIOD, "range": "Monthly", "value_quantity": "Value"},
		"Warehouse Wise Stock Balance": {},
		"Total Stock Summary": {"group_by": "Warehouse"},
		"Warehouse wise Item Balance Age and Value": PERIOD,
		"Batch-Wise Balance History": PERIOD,
		"Item Shortage Report": {},
	}  # fmt: skip


def foreign_marks(company):
	"""Strings that only another unit's records carry, and its telling amounts."""
	marks = []
	for other, abbr in UNITS.items():
		if other != company:
			marks += [other, f" - {abbr}", f"ZT-{abbr}"]
			marks += [f": {table[other]}.0" for table in (report_data.OUTSTANDING, report_data.OPENING, report_data.BANK, report_data.RECEIVABLE, report_data.BUDGET)]
	return marks


class TestCompanyReports(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.state = report_data.build()
		cls.password = frappe.generate_hash(length=24)
		roles = (*surfaces_tests.ROLES, "Purchase Manager", "Purchase Master Manager", "Auditor", "Principal", "Prepared Report User")
		frappe.get_doc(
			{"doctype": "User", "email": USER, "first_name": "Zt Reports", "send_welcome_email": 0, "new_password": cls.password,
			 "roles": [{"role": role} for role in roles]}
		).insert()  # fmt: skip
		frappe.db.commit()

	@classmethod
	def tearDownClass(cls):
		frappe.db.rollback()
		frappe.db.delete("File", {"attached_to_doctype": "Prepared Report"})
		frappe.db.delete("Prepared Report", {"owner": ["in", [USER, "Administrator"]]})
		frappe.delete_doc("User", USER, force=True, ignore_permissions=True)
		report_data.remove(cls.state)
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

	def run_report(self, device, name, filters):
		response = device.call("post", "/api/method/frappe.desk.query_report.run", json={"report_name": name, "filters": filters, "ignore_prepared_report": 1})
		body = response.json or {}
		return response.status_code, body.get("message") or {}, str(body.get("exception") or body.get("_server_messages") or "")

	def test_every_allowed_report_shows_one_company(self):
		self.assertEqual(set(filters_for(A)), set(SAFE_REPORTS))
		problems, empty = [], {}
		for user in (USER, "Administrator"):
			device = self.device(user=user)
			for company in (A, B, C, A):
				self.assertEqual(device.switch(company).status_code, 200)
				for name, filters in filters_for(company).items():
					# no company sent: the server must supply it
					status, message, error = self.run_report(device, name, filters)
					if status != 200:
						problems.append((user, company, name, status, error[:200]))
						continue
					text = json.dumps(message, default=str)
					if found := [mark for mark in foreign_marks(company) if mark in text]:
						problems.append((user, company, name, "shows", found[:4]))
					if not message.get("result"):
						empty.setdefault(name, set()).add(user)
		self.assertEqual(problems, [])
		self.assertEqual(empty, {})

	def test_another_company_and_its_records_are_refused(self):
		frappe.db.set_value("Company", "Setup Co", "is_group", 1)
		frappe.db.commit()
		self.addCleanup(frappe.db.commit)
		self.addCleanup(frappe.db.set_value, "Company", "Setup Co", "is_group", 0)
		bank_b = frappe.db.get_value("Account", {"company": B, "account_type": "Bank", "is_group": 0})
		asked = [
			("General Ledger", {**PERIOD, "company": B}),
			("General Ledger", {**PERIOD, "company": "Setup Co"}),
			("General Ledger", {**PERIOD, "company": [A, B]}),
			("General Ledger", {**PERIOD, "account": ["Cash - SUB"]}),
			("General Ledger", {**PERIOD, "cost_center": ["Kitchen - SUB"]}),
			("Stock Balance", {**PERIOD, "warehouse": "Pantry - SUB"}),
			("Stock Balance", {**PERIOD, "warehouse": ["Pantry - SUA", "Pantry - SUB"]}),
			("Bank Reconciliation Statement", {"account": bank_b, "report_date": "2026-05-31"}),
			("Item-wise Purchase Register", {**PERIOD, "price_list": "Zt Buy SUB"}),
			("Item Prices", {"items": "Enabled Items only"}),
			("Consolidated Financial Statement", {**STATEMENT, "report": "Balance Sheet"}),
		]
		for user in (USER, "Administrator"):
			device = self.device(A, user=user)
			for name, filters in asked:
				with self.subTest(user=user, name=name, filters=filters):
					status, message, _error = self.run_report(device, name, filters)
					self.assertIn(status, (403, 417))
					self.assertFalse(message.get("result"))
			for company, expected in ((None, 200), (B, 403)):
				with self.subTest(user=user, export=company):
					response = device.call(
						"post", "/api/method/frappe.desk.query_report.export_query",
						data={"report_name": "General Ledger", "file_format_type": "CSV",
						      "filters": json.dumps({**PERIOD, "categorize_by": "Categorize by Voucher (Consolidated)", **({"company": company} if company else {})})},
					)  # fmt: skip
					self.assertEqual(response.status_code >= 400, expected >= 400, response.status_code)
					if expected == 200:
						self.assertIn("Cash - SUA", response.get_data(as_text=True))
						self.assertNotIn(" - SUB", response.get_data(as_text=True))

	def test_saved_views_cannot_bring_another_companys_filters(self):
		bank_b = frappe.db.get_value("Account", {"company": B, "account_type": "Bank", "is_group": 0})
		views = {
			"company": ("General Ledger", {**PERIOD, "company": B}),
			"no company": ("General Ledger", {**PERIOD}),
			"account": ("General Ledger", {**PERIOD, "company": A, "account": [bank_b]}),
			"cost center": ("General Ledger", {**PERIOD, "company": A, "cost_center": ["Kitchen - SUB"]}),
			"warehouse": ("Stock Balance", {**PERIOD, "company": A, "warehouse": ["Pantry - SUB"]}),
			"own": ("General Ledger", {**PERIOD, "company": A, "categorize_by": "Categorize by Voucher (Consolidated)"}),
		}
		for label, (base, stored) in views.items():
			name = f"Zt View {label}"
			frappe.get_doc(
				{"doctype": "Report", "report_name": name, "report_type": "Custom Report", "reference_report": base, "is_standard": "No",
				 "ref_doctype": frappe.db.get_value("Report", base, "ref_doctype"), "json": json.dumps({"columns": [], "filters": stored})}
			).insert(ignore_permissions=True)  # fmt: skip
			self.addCleanup(frappe.db.commit)
			self.addCleanup(frappe.delete_doc, "Report", name, force=True, ignore_permissions=True)
		frappe.db.commit()
		for user in (USER, "Administrator"):
			device = self.device(user=user)
			for company in (A, B):
				self.assertEqual(device.switch(company).status_code, 200)
				for label, (base, stored) in views.items():
					with self.subTest(user=user, company=company, view=label):
						# what the desk sends on first load: its own filters, and are_default_filters left true
						response = device.call("post", "/api/method/frappe.desk.query_report.run",
							json={"report_name": f"Zt View {label}", "filters": filters_for(company)[base], "ignore_prepared_report": 1})  # fmt: skip
						text = json.dumps((response.json or {}).get("message"), default=str)
						# a view runs only in the company it was saved for
						mine = (label == "own" and company == A) or (label == "company" and company == B)
						self.assertEqual(response.status_code == 200, mine, response.status_code)
						if mine:
							self.assertIn(f"Cash - {UNITS[company]}", text)
							self.assertNotIn(f" - {UNITS[B if company == A else A]}", text)
							self.assertEqual(response.json["message"]["custom_filters"]["company"], company)

	def test_only_a_saved_view_borrows_another_reports_approval(self):
		with login_session(A):
			context = company_context.current()
			for report_type, allowed in (("Custom Report", True), ("Query Report", False)):
				row = frappe._dict(report_type=report_type, reference_report="General Ledger")
				with self.subTest(report_type=report_type), patch.object(frappe.db, "get_value", return_value=row):
					if allowed:
						self.assertEqual(reports.check("Zt Saved", {}, context, refuse)["company"], A)
					else:
						self.assertRaisesRegex(frappe.ValidationError, "not available", reports.check, "Zt Saved", {}, context, refuse)

	def test_no_report_without_a_chosen_company(self):
		device = self.device()
		for name, filters in (("General Ledger", PERIOD), ("General Ledger", {**PERIOD, "company": A}), ("Stock Projected Qty", {})):
			self.assertGreaterEqual(self.run_report(device, name, filters)[0], 400, name)

	def test_figures_agree_with_each_companys_own_ledger(self):
		device = self.device()
		for company, abbr in UNITS.items():
			self.assertEqual(device.switch(company).status_code, 200)
			filters = filters_for(company)
			rows = lambda name: [r for r in self.run_report(device, name, filters[name])[1]["result"] if isinstance(r, dict)]  # noqa: E731, B023
			with self.subTest(company=company):
				ledger = frappe.db.sql(
					"select sum(debit), sum(credit) from `tabGL Entry` where company=%s and is_cancelled=0 and is_opening='No'"
					" and posting_date between %s and %s",
					(company, PERIOD["from_date"], PERIOD["to_date"]),
				)[0]
				total = next(r for r in rows("General Ledger") if str(r.get("account")).strip("'") == "Total")
				self.assertAlmostEqual(total["debit"], ledger[0], 2)
				self.assertAlmostEqual(total["credit"], ledger[1], 2)
				closing = next(r for r in rows("General Ledger") if str(r.get("account")).strip("'").startswith("Closing"))
				everything = frappe.db.sql(
					"select sum(debit), sum(credit) from `tabGL Entry` where company=%s and is_cancelled=0 and posting_date<=%s",
					(company, PERIOD["to_date"]),
				)[0]
				self.assertAlmostEqual(closing["debit"] - closing["credit"], everything[0] - everything[1], 2)

				cash = next(r for r in rows("Trial Balance") if r.get("account") == f"Cash - {abbr}")
				balance = frappe.db.sql(
					"select sum(debit-credit) from `tabGL Entry` where company=%s and account=%s and is_cancelled=0 and posting_date<=%s",
					(company, f"Cash - {abbr}", PERIOD["to_date"]),
				)[0][0]
				self.assertAlmostEqual(cash["closing_debit"] - cash["closing_credit"], balance, 2)

				owed = sum(r["outstanding"] for r in rows("Accounts Payable") if r.get("voucher_no"))
				self.assertEqual(owed, report_data.OUTSTANDING[company])

				stored = frappe.db.sql(
					"select sum(b.actual_qty), sum(b.stock_value) from tabBin b join tabWarehouse w on w.name=b.warehouse where w.company=%s", company
				)[0]
				stock = [r for r in rows("Stock Balance") if r.get("item_code")]
				self.assertAlmostEqual(sum(r["bal_qty"] for r in stock), stored[0], 2)
				self.assertAlmostEqual(sum(r["bal_val"] for r in stock), stored[1], 2)

				billed = frappe.db.sql("select sum(base_grand_total) from `tabPurchase Invoice` where company=%s and docstatus=1", company)[0][0]
				register = [r for r in rows("Purchase Register") if r.get("voucher_no")]
				self.assertAlmostEqual(sum(r["grand_total"] for r in register), float(billed), 2)

	def test_a_finished_report_stays_with_its_company(self):
		for user in (USER, "Administrator"):
			with self.subTest(user=user):
				device = self.device(A, user=user)
				made = device.call("post", "/api/method/frappe.core.doctype.prepared_report.prepared_report.make_prepared_report",
					json={"report_name": "Stock Balance", "filters": PERIOD})  # fmt: skip
				self.assertEqual(made.status_code, 200)
				name = made.json["message"]["name"]
				self.assertEqual(json.loads(frappe.db.get_value("Prepared Report", name, "filters"))["company"], A)
				get = [f"/api/resource/Prepared%20Report/{name}", f"/api/method/frappe.client.get?doctype=Prepared%20Report&name={name}",
					f"/api/method/frappe.desk.form.load.getdoc?doctype=Prepared%20Report&name={name}"]  # fmt: skip
				for url in get:
					self.assertEqual(device.call("get", url).status_code, 200, url)
				self.assertEqual(device.switch(B).status_code, 200)
				download = f"/api/method/frappe.core.doctype.prepared_report.prepared_report.download_attachment?dn={name}"
				for url in (*get, download):
					self.assertGreaterEqual(device.call("get", url).status_code, 400, url)
				status = self.run_report(device, "Stock Balance", {**PERIOD, "prepared_report_name": name})[0]
				self.assertGreaterEqual(status, 400)
				listed = device.call("get", "/api/resource/Prepared%20Report?limit_page_length=0").json["data"]
				self.assertNotIn(name, [row["name"] for row in listed])

	def check(self, company, method, **form):
		with login_session(company):
			frappe.local.form_dict = frappe._dict(form)
			frappe.local.request = frappe._dict(path=form.pop("path", "/api/method/x"))
			reports.check_request(method, company_context.current(), refuse)

	def test_emailed_reports_and_saved_files(self):
		self.addCleanup(setattr, frappe.local, "request", getattr(frappe.local, "request", None))
		send = "frappe.email.doctype.auto_email_report.auto_email_report.send_now"
		for stored, allowed in (({"company": A, **PERIOD}, True), ({"company": B, **PERIOD}, False), (PERIOD, False)):
			saved = frappe._dict(report="General Ledger", filters=json.dumps(stored))
			with self.subTest(stored=stored), patch.object(frappe, "get_doc", return_value=saved):
				if allowed:
					self.check(A, send, name="x")
				else:
					self.assertRaises(frappe.ValidationError, self.check, A, send, name="x")
		def saved_for(company, content):
			report = frappe.get_doc({"doctype": "Prepared Report", "report_name": "Stock Balance", "filters": json.dumps({"company": company})}).insert()
			return frappe.get_doc(
				{"doctype": "File", "file_name": "zt.txt", "content": content, "is_private": 1, "attached_to_doctype": "Prepared Report", "attached_to_name": report.name}
			).insert().file_url  # fmt: skip

		url = saved_for(B, frappe.generate_hash())
		self.check(B, "download", path=url)
		self.assertRaises(frappe.ValidationError, self.check, A, "download", path=url)
		same = frappe.generate_hash()
		shared = saved_for(B, same)
		self.assertEqual(saved_for(A, same), shared)  # one file for both
		self.check(A, "download", path=shared)

	def gl(self, company, where="", *values):
		"""(debit, credit) of the company's live ledger entries."""
		row = frappe.db.sql(
			"select coalesce(sum(debit),0), coalesce(sum(credit),0) from `tabGL Entry` g join tabAccount a on a.name=g.account"
			f" where g.company=%s and g.is_cancelled=0 and g.posting_date<=%s {where}",
			(company, PERIOD["to_date"], *values),
		)[0]
		return float(row[0]), float(row[1])

	def report_of(self, device, name, filters):
		status, message, error = self.run_report(device, name, filters)
		self.assertEqual(status, 200, f"{name}: {error[:200]}")
		return message

	def test_statements_registers_and_stock_ledger_reconcile(self):
		device = self.device()
		for company, abbr in UNITS.items():
			self.assertEqual(device.switch(company).status_code, 200)
			filters = filters_for(company)
			rows = lambda name, **more: [r for r in self.report_of(device, name, {**filters[name], **more})["result"] if isinstance(r, dict) and r]  # noqa: E731, B023
			summary = lambda name, **more: [s["value"] for s in self.report_of(device, name, {**filters[name], **more})["report_summary"] if "value" in s]  # noqa: E731, B023
			named = lambda result, key, name: next(r for r in result if str(r.get(key)).strip("'") == name)  # noqa: E731
			root = lambda kind: self.gl(company, "and a.root_type=%s", kind)  # noqa: E731, B023
			cash_and_bank = "and a.account_type in ('Cash','Bank')"
			with self.subTest(company=company):
				assets, liabilities = root("Asset"), root("Liability")
				income, expense = root("Income"), root("Expense")
				year = "and g.posting_date>='2026-04-01'"
				credit, debit = self.gl(company, f"and a.root_type='Income' {year}")[::-1]
				earned = credit - debit
				debit, credit = self.gl(company, f"and a.root_type='Expense' {year}")
				spent = debit - credit
				self.assertEqual((income[1] - income[0], expense[0] - expense[1]), (earned, spent))  # nothing dated before the year

				# balance sheet: closing balances to date, last year's entry included
				sheet = rows("Balance Sheet", accumulated_values=1)
				for account in (f"Cash - {abbr}", f"Debtors - {abbr}"):
					debit, credit = self.gl(company, "and g.account=%s", account)
					row = named(sheet, "account", account)
					self.assertAlmostEqual(row["total"], debit - credit, 2, account)
				debit, credit = self.gl(company, "and g.account=%s", f"Creditors - {abbr}")
				self.assertAlmostEqual(named(sheet, "account", f"Creditors - {abbr}")["total"], credit - debit, 2)
				total_asset, total_liability, _equity, provisional = summary("Balance Sheet", accumulated_values=1)
				self.assertAlmostEqual(total_asset, assets[0] - assets[1], 2)
				self.assertAlmostEqual(total_liability, liabilities[1] - liabilities[0], 2)
				self.assertAlmostEqual(total_asset, total_liability + provisional, 2)

				self.assertEqual(summary("Profit and Loss Statement"), [earned, spent, earned - spent])

				# cash flow: movement of cash and bank in the year, opening entries excluded
				closing_money = self.gl(company, cash_and_bank)
				before = self.gl(company, f"{cash_and_bank} and (g.posting_date<'2026-04-01' or g.is_opening='Yes')")
				moved = (closing_money[0] - closing_money[1]) - (before[0] - before[1])
				self.assertAlmostEqual(summary("Cash Flow")[-1], moved, 2)

				# receipts and payments: opening, closing and both sides
				paper = rows("Receipts and Payments Account")
				total = named(paper, "particulars", "Total")
				self.assertAlmostEqual(total["receipts"], total["payments"], 2)
				opening = self.gl(company, f"{cash_and_bank} and g.posting_date<'2026-04-01'")
				got = sum(named(paper, "particulars", f"Opening balance ({k})")["receipts"] for k in ("Cash", "Bank"))
				# the unit's opening journal is dated inside the period: funds against Temporary Opening, not a receipt
				self.assertAlmostEqual(got, opening[0] - opening[1] + report_data.OPENING[company], 2)
				self.assertNotIn("Temporary Opening", [r.get("particulars") for r in paper])
				got = sum(named(paper, "particulars", f"Closing balance ({k})")["payments"] for k in ("Cash", "Bank"))
				self.assertAlmostEqual(got, closing_money[0] - closing_money[1], 2)

				# supplier ledger: opening, invoiced, paid, closing, over a window that starts mid way
				start = "2026-05-06"
				party = "and g.party_type='Supplier' and g.party='General Supplier'"
				owed_before = self.gl(company, f"{party} and g.posting_date<%s", start)
				during = self.gl(company, f"{party} and g.posting_date>=%s", start)
				ledger = rows("Supplier Ledger Summary", from_date=start)[0]
				self.assertAlmostEqual(ledger.get("opening_balance", 0), owed_before[1] - owed_before[0], 2)
				self.assertAlmostEqual(ledger.get("invoiced_amount", 0), during[1], 2)
				self.assertAlmostEqual(ledger.get("paid_amount", 0), during[0], 2)
				everything = self.gl(company, party)
				self.assertAlmostEqual(ledger["closing_balance"], everything[1] - everything[0], 2)

				# item-wise register against the submitted invoice lines
				lines = frappe.db.sql(
					"select count(*), sum(i.stock_qty), sum(i.base_net_amount) from `tabPurchase Invoice Item` i"
					" join `tabPurchase Invoice` p on p.name=i.parent where p.company=%s and p.docstatus=1", company
				)[0]
				register = rows("Item-wise Purchase Register")
				self.assertEqual(len(register), lines[0])
				self.assertAlmostEqual(sum(r["stock_qty"] for r in register), lines[1], 2)
				self.assertAlmostEqual(sum(r["amount"] for r in register), float(lines[2]), 2)

				# stock ledger: every movement, and an opening and closing balance for one item
				moved = frappe.db.sql(
					"select count(*), sum(actual_qty), sum(stock_value_difference) from `tabStock Ledger Entry` where company=%s and is_cancelled=0", company
				)[0]
				entries = rows("Stock Ledger")
				self.assertEqual(len(entries), moved[0])
				self.assertAlmostEqual(sum(r["actual_qty"] for r in entries), moved[1], 2)
				self.assertAlmostEqual(sum(r["stock_value_difference"] for r in entries), float(moved[2]), 2)
				store = f"Hostel Store - {abbr}"
				rice = rows("Stock Ledger", from_date="2026-05-01", item_code=["Rice"], warehouse=[store])
				held = surface_data.RICE[abbr]
				self.assertEqual(rice[0]["qty_after_transaction"], held)
				self.assertEqual(rice[-1]["qty_after_transaction"], frappe.db.get_value("Bin", {"item_code": "Rice", "warehouse": store}, "actual_qty"))

				# the seven reports that had no rows now show this unit's own figures
				sold = report_data.RECEIVABLE[company]
				self.assertIn(sold, [r.get("outstanding") for r in rows("Accounts Receivable")])
				self.assertAlmostEqual(rows("Accounts Receivable Summary")[0]["outstanding"], sold + 1, 2)
				self.assertEqual(rows("Customer Ledger Summary")[0]["closing_balance"], sold + report_data.UNPOSTED[company])
				variance = rows("Budget Variance Report")[0]
				self.assertAlmostEqual(variance["budget_2026_2027"], report_data.BUDGET[company], 1)
				self.assertEqual(variance["actual_2026_2027"], report_data.OUTSTANDING[company])
				wrong = rows("General and Payment Ledger Comparison")
				self.assertEqual([(r["gl_balance"], r["pl_balance"]) for r in wrong], [(report_data.UNPOSTED[company], 1)])
				lot = rows("Batch-Wise Balance History")[0]
				self.assertEqual((lot["batch"], lot["balance_qty"]), (f"ZT-{abbr}", report_data.LOTS[company]))
				short = rows("Item Shortage Report")[0]
				self.assertEqual((short["warehouse"], short["projected_qty"]), (f"Pantry - {abbr}", -(1_000 + report_data.LOTS[company])))

	def sheet(self, content):
		"""Rows of an .xlsx as tuples."""
		return [row for row in openpyxl.load_workbook(io.BytesIO(content), read_only=True).active.iter_rows(values_only=True)]

	def export(self, device, name, filters, **more):
		return device.call(
			"post", "/api/method/frappe.desk.query_report.export_query",
			data={"report_name": name, "file_format_type": "Excel", "filters": json.dumps(filters), **more},
		)  # fmt: skip

	def test_excel_files_carry_their_company_and_totals(self):
		device = self.device(user="Administrator")  # the test roles may not export invoices
		for company, abbr in UNITS.items():
			self.assertEqual(device.switch(company).status_code, 200)
			filters = filters_for(company)
			billed = float(frappe.db.sql("select sum(base_grand_total) from `tabPurchase Invoice` where company=%s and docstatus=1", company)[0][0])
			ledger = self.gl(company, "and g.posting_date>=%s and g.is_opening='No'", PERIOD["from_date"])
			for name, expected in (("General Ledger", ledger[0]), ("Purchase Register", billed), ("Stock Ledger", None), ("Receipts and Payments Account", None)):
				with self.subTest(company=company, report=name):
					# the desk sends the filters shown on screen, for the file's heading
					response = self.export(device, name, {**filters[name], "company": company}, include_filters=1, applied_filters=json.dumps({"Company": company}))
					self.assertEqual(response.status_code, 200, response.get_data()[:600])
					rows = self.sheet(response.get_data())
					cells = [cell for row in rows for cell in row]
					self.assertIn(company, cells)
					text = json.dumps(cells, default=str)
					self.assertEqual([mark for mark in foreign_marks(company) if mark in text], [])
					if expected is None:
						shown = self.report_of(device, name, filters[name])["result"]
						key = "actual_qty" if name == "Stock Ledger" else "receipts"
						amounts = [r[key] for r in shown if isinstance(r, dict) and r.get(key)]
						# the last row of the account is its total; every stock movement is a row of its own
						expected = amounts[-1]
					self.assertTrue(any(isinstance(c, int | float) and abs(c - expected) < 0.01 for c in cells), expected)
		self.assertGreaterEqual(self.export(device, "General Ledger", PERIOD, export_in_background=1).status_code, 400)

	def test_auto_email_reports_download_only_in_their_company(self):
		names = {}
		for company in (A, B):
			doc = frappe.get_doc(
				{"doctype": "Auto Email Report", "name": f"Zt Mail {UNITS[company]}", "report": "General Ledger", "user": "Administrator",
				 "email_to": USER, "format": "XLSX", "frequency": "Daily", "enabled": 0,
				 "filters": json.dumps({"company": company, **PERIOD, "categorize_by": "Categorize by Voucher (Consolidated)"})}
			).insert()  # fmt: skip
			names[company] = doc.name
			self.addCleanup(frappe.db.commit)
			self.addCleanup(frappe.delete_doc, "Auto Email Report", doc.name, force=True)
		frappe.db.commit()
		device = self.device(user="Administrator")
		url = "/api/method/frappe.email.doctype.auto_email_report.auto_email_report.download?name="
		for company in (A, B):
			self.assertEqual(device.switch(company).status_code, 200)
			for owner, name in names.items():
				with self.subTest(working=company, report_of=owner):
					response = device.call("get", url + quote(name))
					if owner != company:
						self.assertGreaterEqual(response.status_code, 400)
						continue
					self.assertEqual(response.status_code, 200)
					text = json.dumps(self.sheet(response.get_data()), default=str)
					self.assertIn(f"Cash - {UNITS[company]}", text)
					self.assertEqual([mark for mark in foreign_marks(company) if mark in text], [])

	def test_opening_entries_are_opening_balances_not_receipts(self):
		from zohra_trust.trust_operations.report.receipts_and_payments_account.receipts_and_payments_account import execute

		abbr = UNITS[A]
		cash, bank = f"Cash - {abbr}", frappe.db.get_value("Account", {"company": A, "account_type": "Bank", "is_group": 0})
		temporary = frappe.db.get_value("Account", {"company": A, "account_type": "Temporary"})

		def paper(start, end="2026-06-30"):
			rows = execute({"company": A, "from_date": start, "to_date": end})[1]
			return {r["particulars"]: (r["receipts"], r["payments"]) for r in rows}

		def openings(rows):
			return rows["Opening balance (Cash)"][0], rows["Opening balance (Bank)"][0]

		before = {start: paper(start) for start in ("2026-05-01", "2026-06-01", "2026-06-20")}
		# flagged the ERPNext way, and an unflagged one against Temporary Opening
		one = report_data.journal(A, "2026-06-10", cash, temporary, 700, is_opening="Yes")
		two = report_data.journal(A, "2026-06-10", bank, temporary, 900)
		for entry in (one, two):
			self.addCleanup(entry.cancel)
		for start, old in before.items():
			with self.subTest(start=start):
				new = paper(start)
				self.assertEqual(openings(new), (openings(old)[0] + 700, openings(old)[1] + 900))
				self.assertNotIn("Temporary Opening", new)
				self.assertEqual(new["Total"][0], new["Total"][1])
				self.assertEqual(new["Total"][0], old["Total"][0] + 1600)  # once, not twice
		# a period ending before the entries does not see them
		self.assertEqual(openings(paper("2026-05-01", "2026-06-09")), openings(before["2026-05-01"]))
		self.assertEqual(frappe.db.count("GL Entry", {"voucher_no": one.name, "is_cancelled": 0}), 2)

	def test_emailed_reports_belong_to_their_company(self):
		def mail(company, **values):
			doc = frappe.get_doc(
				{"doctype": "Auto Email Report", "report": "General Ledger", "user": USER, "email_to": USER, "format": "CSV",
				 "frequency": "Daily", "enabled": 1,
				 "filters": json.dumps({"company": company, **PERIOD, "categorize_by": "Categorize by Voucher (Consolidated)"}), **values}
			)  # fmt: skip
			return doc

		for bad in (None, [A, B], "Setup Co Missing"):
			with self.subTest(company=bad):
				self.assertRaises(frappe.ValidationError, mail(bad).insert)
		self.assertRaises(frappe.ValidationError, mail(A, report="Item Prices").insert)
		docs = {company: mail(company, name=f"Zt Sched {UNITS[company]}").insert() for company in (A, B)}
		for doc in docs.values():
			self.addCleanup(frappe.db.commit)
			self.addCleanup(frappe.delete_doc, "Auto Email Report", doc.name, force=True)
		frappe.db.commit()

		# the scheduler: no session, no browser. The mail transport is intercepted; nothing is queued or sent.
		sent = []
		with patch.object(frappe, "sendmail", lambda **kw: sent.append(kw)):
			for company, doc in docs.items():
				with self.subTest(scheduled=company):
					frappe.get_doc("Auto Email Report", doc.name).send()
					text = str(sent[-1]["attachments"][0]["fcontent"])
					self.assertIn(f"Cash - {UNITS[company]}", text)
					self.assertEqual([m for m in (f" - {UNITS[c]}" for c in UNITS if c != company) if m in text], [])
					self.assertEqual(frappe.session.user, "Administrator")
					self.assertIsNone(frappe.flags.zohra_company)
			self.assertEqual(len(sent), 2)
			# saved filters tampered with behind validation: refused and logged, nothing sent
			frappe.db.set_value("Auto Email Report", docs[A].name, "filters", json.dumps(PERIOD))
			frappe.get_doc("Auto Email Report", docs[A].name).send()
			self.assertEqual(len(sent), 2)
			frappe.db.set_value("Auto Email Report", docs[A].name, "filters", docs[A].filters)

		device = self.device(B)
		listed = [r["name"] for r in device.call("get", "/api/resource/Auto%20Email%20Report?limit_page_length=0").json.get("data", [])]
		self.assertNotIn(docs[A].name, listed)
		admin = self.device(B, user="Administrator")
		url = f"/api/resource/Auto%20Email%20Report/{quote(docs[A].name)}"
		self.assertGreaterEqual(admin.call("get", url).status_code, 400)
		self.assertGreaterEqual(admin.call("put", url, json={"enabled": 0}).status_code, 400)
		self.assertGreaterEqual(admin.call("delete", url).status_code, 400)
		self.assertEqual(admin.call("get", f"/api/resource/Auto%20Email%20Report/{quote(docs[B].name)}").status_code, 200)
		created = admin.call("post", "/api/resource/Auto%20Email%20Report", json=mail(A, name="Zt Cross").as_dict(no_nulls=True))
		self.assertGreaterEqual(created.status_code, 400)
		self.assertFalse(frappe.db.exists("Auto Email Report", "Zt Cross"))

	def test_prepared_reports_export_and_failures_stay_in_their_company(self):
		from frappe.core.doctype.prepared_report.prepared_report import generate_report

		device = self.device(A, user="Administrator")
		url = "/api/method/frappe.core.doctype.prepared_report.prepared_report.make_prepared_report"
		name = device.call("post", url, json={"report_name": "Stock Balance", "filters": PERIOD}).json["message"]["name"]
		failed = device.call("post", url, json={"report_name": "Stock Balance", "filters": {**PERIOD, "item_group": "Products"}}).json["message"]["name"]
		frappe.db.rollback()
		generate_report(name)
		frappe.db.set_value("Prepared Report", failed, {"status": "Error", "error_message": "Zt failure"})
		frappe.db.commit()
		filters = {**PERIOD, "prepared_report_name": name}
		response = self.export(device, "Stock Balance", filters)
		self.assertEqual(response.status_code, 200, response.get_data()[:600])
		text = json.dumps(self.sheet(response.get_data()), default=str)
		self.assertIn(f"Hostel Store - {UNITS[A]}", text)
		self.assertEqual([m for m in foreign_marks(A) if m in text], [])
		path = f"/api/resource/Prepared%20Report/{failed}"
		self.assertEqual(device.call("get", path).status_code, 200)
		self.assertEqual(device.switch(B).status_code, 200)
		self.assertGreaterEqual(self.export(device, "Stock Balance", filters).status_code, 400)
		self.assertGreaterEqual(device.call("get", path).status_code, 400)
		listed = [r["name"] for r in device.call("get", "/api/resource/Prepared%20Report?limit_page_length=0").json["data"]]
		self.assertFalse({name, failed} & set(listed))
