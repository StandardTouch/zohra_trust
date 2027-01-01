"""The company picker and the admin-only unit setup."""

import frappe
from frappe import _
from frappe.utils import cint, flt

from zohra_trust.api import prices
from zohra_trust.setup.create_unit import ACCOUNTS, BANK_MODES, create_unit, needs_bank, stored_company_name
from zohra_trust.utils import company_context
from zohra_trust.utils.active_company import unit_setup
from zohra_trust.utils.unit_accounts import bank_ledger_problem, bank_ledgers, ledgers
from zohra_trust.utils.units import (
	candidates,
	check_colour,
	eligible_units,
	is_under,
	readiness,
	readiness_many,
	root_company,
	root_problem,
	usable,
)

TRACKS = ("tracks_residents", "tracks_food_statement", "tracks_results")


@frappe.whitelist()
def units():
	"""Name, colour and logo of each unit the picker offers, and why setup is wrong if it is.

	The user's own Company permissions still apply.
	"""
	message = None
	if root_problem():
		admin = "System Manager" in frappe.get_roles()
		message = f"{root_problem()}. " if admin else ""
		message += _("Open Trust Settings to correct it.") if admin else _("Ask your administrator to finish the company setup.")
	names = eligible_units()
	if not names:
		return {"units": [], "message": message}
	rows = frappe.get_list("Company", filters={"name": ["in", names]}, fields=["name", "company_logo"], order_by="name asc", limit_page_length=0)
	colours = dict(frappe.get_all("Trust Unit Profile", filters={"name": ["in", names]}, fields=["name", "colour"], as_list=True))
	return {"units": [{"name": r.name, "logo": r.company_logo, "colour": colours.get(r.name)} for r in rows], "message": message}


@frappe.whitelist()
def state():
	"""What a tab needs when it loads: the session's company and revision, and what it may choose."""
	context = company_context.current()
	out = units()
	if setup := company_context.setup_companies():
		out["setup"] = setup
	value = company_context.stored() if company_context.interactive() else None
	out.update(company=context and context.company, mode=context and context.mode, revision=(value or {}).get("revision", ""))
	return out


@frappe.whitelist(methods=["POST"])
def switch(company, revision=None):
	return company_context.switch(company, revision)


def parse(values):
	v = frappe._dict(frappe.parse_json(values))
	v.company, v.abbr = stored_company_name(v.company), (v.abbr or "").strip()
	stored = v.company and frappe.db.get_value("Company", v.company, "abbr")
	if stored and stored.lower() == v.abbr.lower():
		v.abbr = stored
	v.residents = cint(v.tracks_residents)
	# a unit is taken to receive a grant unless the administrator says it does not
	v.grant = cint(v.get("receives_grant", 1))
	return v


ACCOUNT_TYPES = {"default_cash_account": "Cash", "default_payable_account": "Payable"}


# blank Company defaults that setup may fill when the unit has exactly one record to fill them with
def company_defaults(company):
	return (
		("default_cash_account", _("Default Cash Account"), "Account", ledgers(company, "Cash")),
		("default_payable_account", _("Default Payable Account"), "Account", ledgers(company, "Payable")),
		("cost_center", _("Cost Center"), "Cost Center", frappe.get_all("Cost Center", {"company": company, "is_group": 0}, pluck="name")),
	)


def inspect(v):
	"""What stands in the way, what setup will add or repair, what to know, and what it keeps. Reads only."""
	blocking, repair, warnings, preserved = [], [], [], []
	result = {"blocking": blocking, "repair": repair, "warnings": warnings, "preserved": preserved}
	if problem := root_problem():
		blocking.append(problem)
		return result
	root = root_company()
	for field, label in (("company", _("Unit name")), ("abbr", _("Short code")), ("unit_type", _("Unit type"))):
		if not v.get(field):
			blocking.append(_("{0} is required").format(label))
	if v.colour:
		try:
			check_colour(v.colour)
		except frappe.ValidationError as e:
			frappe.clear_last_message()
			blocking.append(str(e))
	if blocking:
		return result

	existing = frappe.db.get_value(
		"Company", v.company, ["abbr", "is_group", "default_currency", "enable_perpetual_inventory", "default_letter_head", "company_logo", *[f for f, *_rest in company_defaults(v.company)]], as_dict=True
	)
	profile = existing and frappe.db.get_value("Trust Unit Profile", v.company, ["name", "tracks_residents", "tracks_food_statement", "ration_warehouse"], as_dict=True)

	if not profile and v.residents:
		if not (cint(v.sanctioned_strength) > 0 and v.effective_from):
			blocking.append(_("A unit with students needs its sanctioned strength and the date it applies from"))
		if v.grant and flt(v.grant_rate) <= 0:
			blocking.append(_("Give the grant per student per month, or untick Receives a grant"))
		if not v.grant:
			warnings.append(_("No grant will be calculated for this unit"))
	if not v.letter_head and not (existing and existing.default_letter_head):
		warnings.append(_("No Letter Head chosen"))
	if not (existing and existing.company_logo):
		warnings.append(_("No logo on the Company; initials are shown"))

	bank_needs_name = True
	if not existing:
		if frappe.db.exists("Company", {"abbr": v.abbr}):
			blocking.append(_("The short code {0} is already used").format(v.abbr))
		repair += [
			_("Create {0} under {1} with a copy of its chart of accounts").format(v.company, root),
			_("Create the store, expense heads, cash and bank accounts, payment modes, cost centre and unit profile"),
			_("Add this unit's defaults to the shared items"),
		]
	else:
		if existing.abbr != v.abbr:
			blocking.append(_("{0} already exists with the short code {1}").format(v.company, existing.abbr))
		if existing.is_group:
			blocking.append(_("{0} is a group company, not a unit").format(v.company))
		elif not is_under(v.company, root):
			blocking.append(_("{0} is not under {1}. It is not moved automatically: review it and set Parent Company on the Company yourself").format(v.company, root))
		if existing.default_currency != frappe.db.get_value("Company", root, "default_currency"):
			blocking.append(_("Currency differs from {0}").format(root))
		if existing.enable_perpetual_inventory:
			blocking.append(_("Perpetual Inventory is on for {0}").format(v.company))
		preserved.append(_("The company {0}, its short code and its existing records").format(v.company))
		inspect_existing(v, existing, profile, result)
		bank_needs_name = inspect_bank(v, result)
	if bank_needs_name and not v.bank_name:
		blocking.append(_("{0} is required").format(_("Bank name")))
	return result


def inspect_existing(v, existing, profile, result):
	blocking, repair, preserved = result["blocking"], result["repair"], result["preserved"]
	for field, label, doctype, choices in company_defaults(v.company):
		current = existing[field]
		row = current and frappe.db.get_value(
			doctype, current, ["company", "disabled", "is_group", *(["account_type"] if doctype == "Account" else [])], as_dict=True
		)
		if current and usable(row, v.company, ACCOUNT_TYPES.get(field)):
			preserved.append(f"{label}: {current}")
		elif not current and len(choices) == 1:
			repair.append(_("Set {0} to {1}").format(label, choices[0]))
		else:
			blocking.append(_("{0} is missing or cannot be used. Set it on the Company").format(label))

	abbr = v.abbr
	missing = []
	for name, parent, root_type, *_rest in ACCOUNTS:
		head = frappe.db.get_value("Account", f"{name} - {abbr}", ["root_type", "is_group"], as_dict=True)
		if not head:
			missing.append(name)
			if not frappe.db.exists("Account", f"{parent} - {abbr}"):
				blocking.append(_("The account group {0} is missing from the chart").format(f"{parent} - {abbr}"))
		elif head.root_type != root_type or head.is_group:
			blocking.append(_("The account {0} is not a {1} ledger").format(f"{name} - {abbr}", _(root_type)))
	if missing:
		repair.append(_("Create the expense and income heads: {0}").format(", ".join(missing)))
	repair.append(_("Fill blank report mappings on the existing heads"))

	for mode in ("Cash", *BANK_MODES):
		account = frappe.db.get_value("Mode of Payment Account", {"parent": mode, "company": v.company}, "default_account")
		if account and frappe.db.get_value("Account", account, "company") == v.company:
			preserved.append(f"{mode}: {account}")
		elif account or frappe.db.exists("Mode of Payment Account", {"parent": mode, "company": v.company}):
			blocking.append(_("Mode of Payment {0} has no account of this company. Correct it there").format(mode))
		else:
			repair.append(_("Add this unit's account to the mode of payment {0}").format(mode))

	if not profile:
		repair.append(_("Create the Trust Unit Profile"))
		return
	preserved.append(_("The Trust Unit Profile, its sanction history and its colour"))
	store = profile.ration_warehouse
	if store and not usable(frappe.db.get_value("Warehouse", store, ["company", "disabled", "is_group"], as_dict=True), v.company):
		blocking.append(_("The Ration Warehouse in the profile cannot be used by this unit"))
	elif not store and profile.tracks_food_statement:
		repair.append(_("Set the Ration Warehouse in the profile"))
	if profile.tracks_residents and not frappe.db.exists("Unit Sanction", {"parent": v.company}):
		blocking.append(_("The profile has no sanctioned strength. Add it in the Trust Unit Profile"))


def inspect_bank(v, result):
	"""Say which bank ledger will be used; return whether a bank name is still needed."""
	if not v.bank_account and not needs_bank(v.company):
		result["preserved"].append(_("The bank account and payment modes"))
		return False
	if problem := bank_ledger_problem(v.company, v.bank_account):
		result["blocking"].append(problem)
		result["bank_choices"] = bank_ledgers(v.company)[0]
		return False
	names, default = bank_ledgers(v.company)
	account = v.bank_account or default or (names[0] if names else None)
	if not account:
		result["repair"].append(_("Create a bank account"))
		return True
	if frappe.db.exists("Bank Account", {"company": v.company, "is_company_account": 1, "account": account}):
		result["preserved"].append(_("Bank account: {0}").format(account))
		return False
	result["repair"].append(_("Add a Bank Account record for {0}").format(account))
	return True


@frappe.whitelist()
def preview_unit(values):
	frappe.only_for("System Manager")
	v = parse(values)
	result = inspect(v)
	if v.company and v.abbr:
		prices.check_step(v, result)
	return {**result, "company": v.company}


@frappe.whitelist(methods=["POST"])
def setup_unit(values):
	"""Create what is missing, or nothing: any failure undoes the whole setup."""
	frappe.only_for("System Manager")
	v = parse(values)
	result = inspect(v)
	if not result["blocking"]:
		prices.check_step(v, result)
	if blocking := result["blocking"]:
		frappe.throw("<br>".join(blocking), title=_("Fix these first"))
	frappe.db.savepoint("unit_setup")
	try:
		with unit_setup(v.company):
			apply(v)
			prices.apply_step(v)
		if problems := readiness(v.company)[0]:
			frappe.throw("<br>".join(problems), title=_("The unit could not be completed"))
	except Exception:
		frappe.db.rollback(save_point="unit_setup")
		frappe.clear_cache()
		raise
	return {"company": v.company, "warnings": readiness(v.company)[1]}


def apply(v):
	if frappe.db.exists("Company", v.company):
		for field, _label, _doctype, choices in company_defaults(v.company):
			if not frappe.db.get_value("Company", v.company, field) and len(choices) == 1:
				frappe.db.set_value("Company", v.company, field, choices[0])
	create_unit(
		v.company,
		v.abbr,
		unit_type=v.unit_type,
		sanctioned_strength=cint(v.sanctioned_strength) if v.residents else None,
		grant_rate=flt(v.grant_rate) if v.grant else 0,
		effective_from=v.effective_from,
		order_reference=v.order_reference,
		bank_name=v.bank_name,
		bank_account=v.bank_account,
		tracks={field: cint(v.get(field)) for field in TRACKS},
		colour=v.colour,
		letter_head=v.letter_head,
	)
	profile = frappe.db.get_value("Trust Unit Profile", v.company, ["tracks_food_statement", "ration_warehouse"], as_dict=True)
	if profile.tracks_food_statement and not profile.ration_warehouse:
		frappe.db.set_value("Trust Unit Profile", v.company, "ration_warehouse", f"Hostel Store - {v.abbr}")


@frappe.whitelist()
def check_units():
	"""Readiness of every unit, and what an administrator should look at."""
	frappe.only_for("System Manager")
	root = root_company()
	everyone = frappe.get_all("Company", filters={"is_group": 0}, pluck="name", order_by="name asc")
	names = candidates(root) if root else everyone
	review = []
	if problem := root_problem():
		review.append(problem)
	if root:
		review += [_("{0} is not under {1} and is not offered").format(n, root) for n in everyone if n not in names]
	restricted = frappe.get_all("User Permission", filters={"allow": "Company"}, fields=["user", "for_value"], order_by="user asc")
	review += [_("{0} is limited to {1} by a User Permission").format(r.user, r.for_value) for r in restricted]
	ready = readiness_many(names, notes=True)
	return {"review": review, "units": [{"company": n, "problems": ready[n][0], "notes": ready[n][1]} for n in names]}
