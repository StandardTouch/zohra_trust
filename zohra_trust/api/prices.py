"""Which company each buying price list belongs to: the readiness report and the step in unit setup.

Nothing here assigns a list on its own. The administrator previews a change, then applies it.
"""

import frappe
from frappe import _
from frappe.utils import cint

from zohra_trust.utils.units import candidates, root_company

CREATE, OWN, SHARED, NONE = "Create a price list for this unit", "Use this unit's own price list", "Use a shared price list", "Continue without a price list"
FIELDS = ["name", "enabled", "custom_company", "custom_shared"]


def buying_lists(**filters):
	return frappe.get_all("Price List", filters={"buying": 1, **filters}, fields=FIELDS, order_by="name")


def choices(company):
	"""What the setup dialog may offer this unit."""
	return {
		"own": [row.name for row in buying_lists(enabled=1, custom_company=company, custom_shared=0)] if company else [],
		"shared": [row.name for row in buying_lists(enabled=1, custom_shared=1) if not row.custom_company],
	}


def check_step(v, result):
	"""Adds the price list step of unit setup to the preview. Reads only."""
	result["price_lists"] = offered = choices(v.company)
	current = v.company and frappe.db.get_value("Trust Unit Profile", v.company, "unit_buying_price_list")
	action, name = v.get("price_list_action"), (v.get("price_list") or "").strip()
	if action == CREATE:
		name = name or f"{v.abbr} Buying"
		if frappe.db.exists("Price List", name):
			result["blocking"].append(_("A price list named {0} already exists").format(name))
		else:
			result["repair"].append(_("Create the buying price list {0} for {1}").format(name, v.company))
	elif action in (OWN, SHARED):
		if name not in offered["own" if action == OWN else "shared"]:
			result["blocking"].append(_("Choose one of the offered price lists"))
		else:
			result["repair"].append(_("Use {0} as the buying price list of {1}").format(name, v.company))
	elif current:
		result["preserved"].append(_("Buying price list: {0}").format(current))
	else:
		result["warnings"].append(_("No buying price list: this unit gets no price list rates until one is chosen"))


def apply_step(v):
	action, name = v.get("price_list_action"), (v.get("price_list") or "").strip()
	if action == CREATE:
		name = name or f"{v.abbr} Buying"
		frappe.get_doc(
			{"doctype": "Price List", "price_list_name": name, "buying": 1, "custom_company": v.company,
			 "currency": frappe.db.get_value("Company", v.company, "default_currency")}
		).insert()  # fmt: skip
	elif action not in (OWN, SHARED):
		return
	profile = frappe.get_doc("Trust Unit Profile", v.company)
	profile.unit_buying_price_list = name
	profile.save()


@frappe.whitelist()
def readiness():
	"""Every problem with buying price lists, and how many item prices each one holds."""
	frappe.only_for("System Manager")
	root = root_company()
	companies = candidates(root) if root else frappe.get_all("Company", filters={"is_group": 0}, pluck="name", order_by="name")
	lists = {row.name: row for row in buying_lists()}
	counts = dict(
		frappe.get_all("Item Price", {"buying": 1}, ["price_list", {"COUNT": "*", "as": "total"}], group_by="price_list", as_list=True)
	)
	chosen = dict(frappe.get_all("Trust Unit Profile", {"name": ["in", companies]}, ["name", "unit_buying_price_list"], as_list=True))
	prices = lambda name: _("{0} ({1} item prices)").format(name, counts.get(name, 0))  # noqa: E731

	def wrong(company, name):
		row = lists.get(name)
		if not row:
			return _("{0} uses {1}, which is not a buying price list").format(company, name)
		if not row.enabled:
			return _("{0} uses {1}, which is disabled").format(company, name)
		if not row.custom_shared and row.custom_company != company:
			return _("{0} uses {1}, which is not its own and not shared").format(company, name)

	return {
		"unassigned": [prices(n) for n, r in lists.items() if not r.custom_company and not r.custom_shared],
		"conflicting": [prices(n) for n, r in lists.items() if r.custom_company and r.custom_shared],
		"disabled": [prices(n) for n, r in lists.items() if not r.enabled],
		"without_default": [company for company in companies if not chosen.get(company)],
		"wrong_mapping": [message for company, name in chosen.items() if name and (message := wrong(company, name))],
		"site_default": frappe.db.get_single_value("Buying Settings", "buying_price_list"),
		"lists": list(lists),
		"companies": companies,
	}


def assignment(price_list, company, shared):
	"""The effect of giving a list this owner, and what forbids it. Reads only."""
	frappe.only_for("System Manager")
	company, shared = company or None, cint(shared)
	blocking, changes = [], []
	row = frappe.db.get_value("Price List", price_list, [*FIELDS, "buying"], as_dict=True)
	if not row or not row.buying:
		return {"blocking": [_("{0} is not a buying price list").format(price_list)], "changes": []}
	if company and shared:
		blocking.append(_("A price list is either shared or belongs to one company, not both"))
	if company and frappe.db.get_value("Company", company, "is_group") != 0:
		blocking.append(_("{0} is not a unit").format(company))
	users = frappe.get_all("Trust Unit Profile", {"unit_buying_price_list": price_list}, pluck="name")
	if not shared and (others := [name for name in users if name != company]):
		blocking.append(_("{0} is the price list of {1}. Change that unit first").format(price_list, ", ".join(others)))
	total = frappe.db.count("Item Price", {"price_list": price_list})
	who = _("every company") if shared else company or _("no company")
	changes.append(_("{0} item prices in {1} become visible to {2} only").format(total, price_list, who) if not shared
		else _("{0} item prices in {1} become visible to every company").format(total, price_list))  # fmt: skip
	return {"blocking": blocking, "changes": changes}


@frappe.whitelist()
def preview_assignment(price_list, company=None, shared=0):
	return assignment(price_list, company, shared)


@frappe.whitelist(methods=["POST"])
def assign(price_list, company=None, shared=0):
	if blocking := assignment(price_list, company, shared)["blocking"]:
		frappe.throw("<br>".join(blocking), title=_("Fix these first"))
	doc = frappe.get_doc("Price List", price_list)
	doc.custom_company, doc.custom_shared = company or None, cint(shared)
	doc.save()


@frappe.whitelist()
def valuation_preflight():
	"""Read only. Posted stock entries whose rate did not come from stock history: the ones a recreated stock
	ledger could value differently. To be checked before deployment and before any such recreation."""
	frappe.only_for("System Manager")
	return frappe.db.sql(
		"""
		select sle.company, sle.voucher_type, sle.voucher_no, sle.item_code, sle.warehouse, sle.posting_date,
			sle.actual_qty, sle.valuation_rate
		from `tabStock Ledger Entry` sle
		where sle.is_cancelled = 0 and sle.actual_qty < 0 and not exists (
			select 1 from `tabStock Ledger Entry` earlier
			where earlier.item_code = sle.item_code and earlier.warehouse = sle.warehouse and earlier.is_cancelled = 0
				and earlier.actual_qty > 0 and earlier.posting_datetime <= sle.posting_datetime
		)
		order by sle.company, sle.posting_datetime
		""",
		as_dict=True,
	)
