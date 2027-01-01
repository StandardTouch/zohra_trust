"""Queued work run by a real background worker (ZT-10 and ZT-12).

Actions start over HTTP from a browser session, the user then changes company, and a separate
`worker --burst` process runs the queue. Fixtures are committed and removed again.
"""

import os
import subprocess
import sys
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils.background_jobs import get_queue

from zohra_trust.setup.create_unit import create_company
from zohra_trust.tests.test_company_session import Device, profile

A, B = "Work Unit A", "Work Unit B"
ABBR = {A: "WUA", B: "WUB"}
USER = "zt-worker@example.com"
IMPORT = "frappe.core.doctype.data_import.data_import.form_start_import"
BULK = "frappe.desk.doctype.bulk_update.bulk_update.submit_cancel_or_update_docs"
HEADINGS = "company,posting_date,voucher_type,accounts.account,accounts.debit_in_account_currency,accounts.credit_in_account_currency"


def entry_rows(company, debit, credit, amount):
	return [f"{company},2026-05-01,Journal Entry,{debit},{amount},0", f",,,{credit},0,{amount}"]


def run_worker(queue):
	sites = os.path.abspath(frappe.local.sites_path)
	command = [sys.executable, "-m", "frappe.utils.bench_helper", "frappe", "--site", frappe.local.site, "worker", "--burst", "--queue", queue]
	done = subprocess.run(command, cwd=sites, env={**os.environ, "SITES_PATH": sites}, capture_output=True, text=True, timeout=300)
	assert done.returncode == 0, done.stderr[-2000:]
	frappe.db.rollback()  # see what the worker committed


class TestCompanyWorker(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.password = frappe.generate_hash(length=24)
		for company, abbr in ABBR.items():
			create_company(company, abbr)
			profile(company)
		if not frappe.db.exists("User", USER):
			roles = [{"role": r} for r in ("System Manager", "Accounts Manager", "Accounts User")]
			frappe.get_doc(
				{"doctype": "User", "email": USER, "first_name": "Zt Worker", "send_welcome_email": 0, "new_password": cls.password, "roles": roles}
			).insert()
		frappe.utils.password.update_password(USER, cls.password)
		frappe.db.commit()

	@classmethod
	def tearDownClass(cls):
		frappe.set_user("Administrator")
		entries = frappe.get_all("Journal Entry", {"company": ["in", list(ABBR)]}, pluck="name") or [""]
		for doctype, filters in (
			("GL Entry", {"company": ["in", list(ABBR)]}),
			("Journal Entry Account", {"parent": ["in", entries]}),
			("Journal Entry", {"name": ["in", entries]}),
		):
			frappe.db.delete(doctype, filters)
		for name in frappe.get_all("Data Import", {"reference_doctype": "Journal Entry"}, pluck="name"):
			frappe.db.delete("Data Import Log", {"data_import": name})
			frappe.delete_doc("Data Import", name, force=True, ignore_permissions=True)
		for name in frappe.get_all("File", {"file_name": ["like", "zt-worker%"]}, pluck="name"):
			frappe.delete_doc("File", name, force=True, ignore_permissions=True)
		for company in ABBR:
			profile(company, add=False)
			frappe.delete_doc("Company", company, force=True, ignore_permissions=True)
		frappe.delete_doc("User", USER, force=True, ignore_permissions=True)
		frappe.db.commit()
		super().tearDownClass()

	def setUp(self):
		for queue in ("default", "short"):
			get_queue(queue).empty()
		self.device = Device()
		self.assertEqual(self.device.login(USER, self.password), 200)
		self.assertEqual(self.device.switch(A).status_code, 200)

	def data_import(self, *entries):
		content = "\n".join([HEADINGS, *(line for rows in entries for line in rows)])
		upload = frappe.get_doc(
			{"doctype": "File", "file_name": f"zt-worker-{frappe.generate_hash(length=6)}.csv", "content": content, "is_private": 1}
		).insert()
		doc = frappe.get_doc(
			{"doctype": "Data Import", "reference_doctype": "Journal Entry", "import_type": "Insert New Records",
			 "import_file": upload.file_url, "submit_after_import": 1}
		).insert()  # fmt: skip
		frappe.db.commit()
		return doc.name

	def queued(self, path, body):
		"""POST as a production server would: the action goes to redis instead of running at once."""
		with patch("frappe.in_test", False), patch("frappe.utils.scheduler.is_scheduler_inactive", return_value=False):
			response = self.device.call("post", f"/api/method/{path}", json=body)
		self.assertEqual(response.status_code, 200, str(response.json)[:800])
		return response

	def entries(self, company, **filters):
		return frappe.get_all("Journal Entry", {"company": company, **filters}, pluck="name")

	def test_an_import_runs_in_the_company_it_was_started_from(self):
		before = {c: len(self.entries(c)) for c in ABBR}
		name = self.data_import(
			entry_rows(A, "Cash - WUA", "Cash - WUA", 11),  # valid
			entry_rows(A, "Cash - WUA", "Cash - WUB", 12),  # mixed companies
			entry_rows(B, "Cash - WUB", "Cash - WUB", 13),  # the other company altogether
		)
		self.queued(IMPORT, {"data_import": name})
		self.assertEqual(get_queue("default").count, 1)
		self.assertEqual(self.device.switch(B).status_code, 200)  # before the worker picks it up
		run_worker("default")

		made = self.entries(A, docstatus=1)
		self.assertEqual(len(made) - before[A], 1)
		self.assertEqual(len(self.entries(B)), before[B])
		self.assertEqual(set(frappe.get_all("GL Entry", {"voucher_no": ["in", made]}, pluck="company")), {A})
		self.assertEqual(frappe.db.count("GL Entry", {"company": B}), 0)
		logs = frappe.get_all("Data Import Log", {"data_import": name}, pluck="success", order_by="log_index asc")
		self.assertEqual(logs, [1, 0, 0])
		self.assertEqual(frappe.db.get_value("Data Import", name, "status"), "Partial Success")
		print(f"ZT-10/12 evidence: import {name} logs {logs}, {len(made) - before[A]} new entry in {A}, 0 in {B}")

	def test_a_job_that_may_no_longer_run_fails_and_writes_nothing(self):
		before = frappe.db.count("Journal Entry")
		for lose, restore in (
			(lambda: profile(A, add=False), lambda: profile(A)),  # the unit stops being ready
			(lambda: frappe.db.set_value("User", USER, "enabled", 0), lambda: frappe.db.set_value("User", USER, "enabled", 1)),
		):
			name = self.data_import(entry_rows(A, "Cash - WUA", "Cash - WUA", 21))
			self.queued(IMPORT, {"data_import": name})
			queue = get_queue("default")
			failed = set(queue.failed_job_registry.get_job_ids())
			lose()
			frappe.db.commit()
			try:
				run_worker("default")
			finally:
				restore()
				frappe.db.commit()
			self.assertEqual(frappe.db.count("Journal Entry"), before)
			self.assertEqual(frappe.db.count("Data Import Log", {"data_import": name}), 0)
			self.assertTrue(set(queue.failed_job_registry.get_job_ids()) - failed)

	def test_a_queued_bulk_submit_keeps_its_company(self):
		names = []
		for _i in range(20):  # Frappe queues from 20
			doc = frappe.get_doc(
				{"doctype": "Journal Entry", "company": A, "posting_date": "2026-05-02",
				 "accounts": [{"account": "Cash - WUA", "debit_in_account_currency": 1}, {"account": "Cash - WUA", "credit_in_account_currency": 1}]}
			).insert()  # fmt: skip
			names.append(doc.name)
		frappe.db.commit()
		self.queued(BULK, {"doctype": "Journal Entry", "docnames": frappe.as_json(names), "action": "submit"})
		self.assertEqual(get_queue("short").count, 1)
		self.device.switch(B)
		run_worker("short")
		self.assertEqual(len(self.entries(A, name=["in", names], docstatus=1)), 20)
		self.assertEqual(set(frappe.get_all("GL Entry", {"voucher_no": ["in", names]}, pluck="company")), {A})
