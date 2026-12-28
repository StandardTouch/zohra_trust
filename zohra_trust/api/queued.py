"""Frappe queues large actions and imports with no company. These replace those entry points (hooks:
override_whitelisted_methods) so the company and user go inside the job itself.
"""

import frappe
from frappe import _
from frappe.utils.background_jobs import is_job_enqueued

from zohra_trust.utils.active_company import working_company
from zohra_trust.utils.ownership import company_field


def queue(job, queue_name, company, timeout=1000, job_id=None, now=False, event=None, **kwargs):
	frappe.enqueue(
		"zohra_trust.utils.company_context.run_for_company",
		queue=queue_name, timeout=timeout, job_id=job_id, now=now, event=event,
		job=job, company=company, actor=frappe.session.user, **kwargs,
	)  # fmt: skip


@frappe.whitelist()
def form_start_import(data_import: str):
	from frappe.core.doctype.data_import import data_import as native
	from frappe.utils.scheduler import is_scheduler_inactive

	company = working_company()
	if not company:
		return native.form_start_import(data_import)
	frappe.get_doc("Data Import", data_import).check_permission("write")
	run_now = frappe.in_test or frappe.conf.developer_mode
	if is_scheduler_inactive() and not run_now:
		frappe.throw(_("Scheduler is inactive. Cannot import data."), title=_("Scheduler Inactive"))
	job_id = f"data_import||{data_import}"
	if is_job_enqueued(job_id):
		return False
	queue(
		"frappe.core.doctype.data_import.data_import.start_import", "default", company,
		timeout=10000, job_id=job_id, now=run_now, event="data_import", data_import=data_import,
	)  # fmt: skip
	return True


@frappe.whitelist()
def submit_cancel_or_update_docs(
	doctype: str, docnames: str | list, action: str = "submit", data: str | dict | None = None, task_id: str | None = None
):
	from frappe.desk.doctype.bulk_update import bulk_update as native

	names = frappe.parse_json(docnames) if isinstance(docnames, str) else docnames
	# Frappe queues from 20 to 500 documents
	if company_field(doctype) and 20 <= len(names) <= 500 and (company := working_company()):
		frappe.msgprint(_("Bulk operation is enqueued in background."), alert=True)
		queue(
			"frappe.desk.doctype.bulk_update.bulk_update._bulk_action", "short", company,
			doctype=doctype, docnames=names, action=action, data=data, task_id=task_id,
		)  # fmt: skip
		return
	return native.submit_cancel_or_update_docs(doctype, names, action, data, task_id)


@frappe.whitelist()
def delete_items():
	from frappe.desk import reportview

	doctype, items = frappe.form_dict.get("doctype"), frappe.parse_json(frappe.form_dict.get("items"))
	# Frappe queues more than 10
	if company_field(doctype) and len(items) > 10 and (company := working_company()):
		queue("frappe.desk.reportview.delete_bulk", "default", company, doctype=doctype, items=sorted(items, reverse=True))
		return
	return reportview.delete_items()


@frappe.whitelist()
def bulk_workflow_approval(docnames: str, doctype: str, action: str):
	from frappe.model import workflow

	names = frappe.parse_json(docnames)
	if company_field(doctype) and 20 <= len(names) <= 500 and (company := working_company()):
		queue("frappe.model.workflow._bulk_workflow_action", "short", company, docnames=names, doctype=doctype, action=action)
		return
	return workflow.bulk_workflow_approval(docnames, doctype, action)
