"""Which companies are units a user can work in, what each is missing, and its colour."""

import re

import frappe
from frappe import _

from zohra_trust.utils.sanction import get_unit_sanction

# dark enough for white text
COLOURS = ("#c2410c", "#15803d", "#1d4ed8", "#7e22ce", "#0f766e", "#be123c", "#854d0e", "#3730a3")


def free_colour():
	"""The first palette colour no unit has; when all are taken they repeat in turn."""
	used = [c.lower() for c in frappe.get_all("Trust Unit Profile", pluck="colour") if c]
	return next((c for c in COLOURS if c not in used), COLOURS[len(used) % len(COLOURS)])


def check_colour(colour):
	"""The company name is printed in white on this colour, so it needs a 4.5 : 1 contrast."""
	if not re.fullmatch(r"#[0-9a-fA-F]{6}", colour or ""):
		frappe.throw(_("Colour must look like #1d4ed8"))
	channels = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
	r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
	if 1.05 / (0.2126 * r + 0.7152 * g + 0.0722 * b + 0.05) < 4.5:
		frappe.throw(_("Colour {0} is too light to read white text on. Choose a darker one").format(colour))


def root_company():
	return frappe.db.get_single_value("Trust Settings", "root_company")


def root_row(root=None):
	"""The parent company with its place in the tree, or None when it is not set or is not a group."""
	root = root or root_company()
	row = root and frappe.db.get_value("Company", root, ["name", "is_group", "lft", "rgt", "default_currency"], as_dict=True)
	return row if row and row.is_group else None


def is_under(company, root):
	node = frappe.db.get_value("Company", company, ["lft", "rgt"], as_dict=True)
	top = root_row(root)
	return bool(node and top and node.lft > top.lft and node.rgt < top.rgt)


def candidates(root):
	"""Every non-group company below the parent company, however deep."""
	top = root_row(root)
	if not top:
		return []
	return frappe.get_all(
		"Company", filters={"is_group": 0, "lft": [">", top.lft], "rgt": ["<", top.rgt]}, pluck="name", order_by="name asc"
	)


def usable(row, company, account_type=None):
	"""A record a transaction of this company can post to: its own, enabled, not a group, of the right type."""
	return bool(
		row and row.company == company and not row.disabled and not row.is_group
		and (not account_type or row.account_type == account_type)
	)


def readiness_many(companies, notes=False):
	"""{company: (problems that keep it out of the picker, notes that do not)}.

	Reads in batches, so the number of queries does not grow with the number of units.
	"""
	if not companies:
		return {}
	root_name = root_company()
	root = root_row(root_name)

	def rows(doctype, filters, fields):
		return frappe.get_all(doctype, filters=filters, fields=fields)

	docs = rows(
		"Company",
		{"name": ["in", companies]},
		["name", "lft", "rgt", "default_currency", "enable_perpetual_inventory", "default_cash_account", "cost_center", "default_payable_account", "default_letter_head", "company_logo"],
	)
	profiles = {
		p.name: p
		for p in rows("Trust Unit Profile", {"name": ["in", companies]}, ["name", "tracks_residents", "tracks_food_statement", "ration_warehouse"])
	}

	def records(doctype, names, *extra):
		names = sorted({n for n in names if n})
		fields = ["name", "company", "disabled", "is_group", *extra]
		return {r.name: r for r in rows(doctype, {"name": ["in", names]}, fields)} if names else {}

	mode_on = frappe.db.get_value("Mode of Payment", "Cash", "enabled")
	cash = {
		r.company: r.default_account
		for r in rows("Mode of Payment Account", {"parent": "Cash", "company": ["in", companies]}, ["company", "default_account"])
	}
	banks = {}
	for r in rows(
		"Bank Account",
		{"company": ["in", companies], "is_company_account": 1, "disabled": 0, "account": ["is", "set"]},
		["company", "account"],
	):
		banks.setdefault(r.company, []).append(r.account)
	accounts = records(
		"Account",
		[d.default_cash_account for d in docs]
		+ [d.default_payable_account for d in docs]
		+ list(cash.values())
		+ [a for linked in banks.values() for a in linked],
		"account_type",
	)
	centres = records("Cost Center", [d.cost_center for d in docs])
	stores = records("Warehouse", [p.ration_warehouse for p in profiles.values()])
	sanctioned = {r.parent for r in rows("Unit Sanction", {"parent": ["in", companies], "parenttype": "Trust Unit Profile"}, ["parent"])}

	out = {}
	for doc in docs:
		company, problems, remarks = doc.name, [], []
		if root_name and not (root and doc.lft > root.lft and doc.rgt < root.rgt):
			problems.append(_("{0} is not under {1}").format(company, root_name))
		if root and doc.default_currency != root.default_currency:
			problems.append(_("Currency differs from {0}").format(root_name))
		if doc.enable_perpetual_inventory:
			problems.append(_("Perpetual Inventory must be off"))
		unset = _("{0} is not set for this unit, or cannot be used")
		if not usable(accounts.get(doc.default_cash_account), company, "Cash"):
			problems.append(unset.format(_("Default Cash Account")))
		if not usable(accounts.get(doc.default_payable_account), company, "Payable"):
			problems.append(unset.format(_("Default Payable Account")))
		if not usable(centres.get(doc.cost_center), company):
			problems.append(unset.format(_("Cost Center")))
		if not (mode_on and usable(accounts.get(cash.get(company)), company, "Cash")):
			problems.append(_("The Cash mode of payment has no usable cash account for this unit"))
		if not any(usable(accounts.get(a), company, "Bank") for a in banks.get(company, [])):
			problems.append(_("No enabled company Bank Account with a usable bank ledger"))
		profile = profiles.get(company)
		if not profile:
			problems.append(_("No Trust Unit Profile"))
		else:
			if (profile.tracks_food_statement or profile.ration_warehouse) and not usable(stores.get(profile.ration_warehouse), company):
				problems.append(unset.format(_("Ration Warehouse")))
			if profile.tracks_residents and company not in sanctioned:
				problems.append(_("No sanctioned strength is entered"))
			elif profile.tracks_residents and notes and not get_unit_sanction(company, frappe.utils.today()):
				# a warning only: the books stay open, and enrollment and attendance check their own dates
				remarks.append(_("No sanctioned strength is in force today"))
		if not doc.default_letter_head:
			remarks.append(_("No Letter Head chosen on the Company"))
		if not doc.company_logo:
			remarks.append(_("No logo on the Company; initials are shown"))
		out[company] = (problems, remarks)
	return out


def readiness(company):
	return readiness_many([company], notes=True)[company]


def root_problem():
	"""Why the parent company cannot be used, or None."""
	name = root_company()
	if not name:
		return _("The Parent Company is not set in Trust Settings")
	if not root_row(name):
		return _("The Parent Company {0} in Trust Settings is not a group company").format(name)


def eligible_units():
	"""Units the picker may offer.

	A parent company that is set but unusable offers nothing. Before one is chosen, only companies
	with a Trust Unit Profile are offered, so an unrelated company never appears.
	"""
	root = root_company()
	if root:
		names = candidates(root)
		ready = readiness_many(names)
		return [n for n in names if not ready[n][0]]
	with_profile = frappe.get_all("Trust Unit Profile", pluck="company")
	return frappe.get_all("Company", filters={"is_group": 0, "name": ["in", with_profile]}, pluck="name", order_by="name asc") if with_profile else []


def is_eligible(company):
	"""The same rule as `eligible_units`, for one company."""
	if frappe.db.get_value("Company", company, "is_group") != 0:
		return False
	if root_company():
		return is_under(company, root_company()) and not readiness_many([company])[company][0]
	return bool(frappe.db.exists("Trust Unit Profile", company))
