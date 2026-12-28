"""Which company a record belongs to. The one place that answers it (spec 11).

direct          a `company` link on the DocType (ERPNext and ours)
special         Trust Student.home_unit, Student Enrollment.unit
inherited       child rows follow their parent; files and print follow the document they belong to
linked          warehouses, accounts and other owned records a document points at must be its company's
shared          DocTypes with no company field (Item, Supplier, Trust Class ...)
shared + rows   shared masters with per-company child rows (Item Default, Mode of Payment Account ...)
administrative  Company, Trust Settings, Trust School
"""

import frappe

SPECIAL_FIELDS = {"Student Enrollment": "unit", "Trust Student": "home_unit"}
# Company itself feeds the picker; Trust School.company is not ownership
NOT_SEPARATED = ("Company", "Trust School")
# ERPNext and Frappe use these without a company on purpose. Every other blank owner is nobody's.
SHARED_WHEN_BLANK = ("Communication", "Email Account", "Email Digest", "Authorization Rule", "Department")
# what a System Manager may work on for a company that is not a ready unit: setup, never entries
SETUP_DOCTYPES = (
	"Account", "Warehouse", "Cost Center", "Bank Account", "Department", "Trust Unit Profile",
	"Item Tax Template", "Sales Taxes and Charges Template", "Purchase Taxes and Charges Template",
)  # fmt: skip
# a girl may move between units: scripts may change her home unit, and records of the unit she left
# still name her (REQUIREMENTS.md). Any other record must name a girl of its own unit.
HISTORIC_LINKS = ("Trust Student",)


def company_field(doctype):
	"""The field that says which company a record belongs to, or None when the DocType is not owned."""
	if not doctype or doctype in NOT_SEPARATED:
		return None
	if doctype in SPECIAL_FIELDS:
		return SPECIAL_FIELDS[doctype]
	meta = frappe.get_meta(doctype)
	if meta.istable or meta.issingle or meta.is_virtual:
		return None
	field = meta.get_field("company")
	return "company" if field and field.fieldtype == "Link" and field.options == "Company" else None


def owned_parents(child):
	"""[(parent DocType, its company field)] for the owned DocTypes that hold this child table."""
	cache = frappe.flags.setdefault("zohra_parents", {})
	if child not in cache:
		filters = {"options": child, "fieldtype": ["in", ["Table", "Table MultiSelect"]]}
		names = {*frappe.get_all("DocField", filters=filters, pluck="parent"), *frappe.get_all("Custom Field", filters=filters, pluck="dt")}
		cache[child] = [(p, company_field(p)) for p in sorted(names) if company_field(p)]
	return cache[child]


def links_of(rows):
	"""{target DocType: {names}} for every link and dynamic link on the given documents and rows."""
	out = {}
	for row in rows:
		meta = frappe.get_meta(row.doctype)
		for df in meta.get("fields", {"fieldtype": ["in", ["Link", "Dynamic Link"]]}):
			# inter-company references point at the other company's document on purpose
			if df.fieldname.startswith("inter_company"):
				continue
			value = row.get(df.fieldname)
			target = df.options if df.fieldtype == "Link" else row.get(df.options)
			if value and target:
				out.setdefault(target, set()).add(value)
	return out


def owners_of(links):
	"""{(DocType, name): record with owner_company} for the linked records that are owned. One query per DocType."""
	out = {}
	for target, names in links.items():
		if not frappe.db.exists("DocType", target, cache=True) or not (field := company_field(target)):
			continue
		fields = ["name", f"{field} as owner_company"] + (["is_company_account"] if target == "Bank Account" else [])
		for row in frappe.get_all(target, filters={"name": ["in", list(names)]}, fields=fields):
			out[target, row.name] = row
	return out


def shared_when_blank(doctype, row):
	"""A blank owner means shared only where listed: everywhere else it means nobody's."""
	return doctype in SHARED_WHEN_BLANK or (doctype == "Bank Account" and not row.get("is_company_account"))


def keeps_history(doc, student, company):
	"""A record of the unit a girl has left may keep naming her. A new enrollment may not."""
	if doc.doctype == "Student Enrollment" and (doc.is_new() or doc.has_value_changed("student")):
		return False
	return bool(frappe.db.exists("Student Enrollment", {"student": student, "unit": company}))


def foreign_link(doc, company):
	"""(DocType, name, its company) of the first linked record this company may not use, or None."""
	for (target, name), row in owners_of(links_of([doc, *doc.get_all_children()])).items():
		if row.owner_company == company or (not row.owner_company and shared_when_blank(target, row)):
			continue
		if target in HISTORIC_LINKS and keeps_history(doc, name, company):
			continue
		return target, name, row.owner_company


def company_rows(doc):
	"""(table field, [(row, companies)]) for the tables of a shared master that hold company settings.

	A row belongs to the company it names, or to the company of the records it points at.
	"""
	for df in doc.meta.get_table_fields():
		child = frappe.get_meta(df.options)
		links = child.get("fields", {"fieldtype": ["in", ["Link", "Dynamic Link"]]})
		named = next((f.fieldname for f in links if f.options == "Company"), None)
		if not named and not any(f.fieldtype == "Dynamic Link" or company_field(f.options) for f in links):
			continue
		rows = doc.get(df.fieldname)
		owners = owners_of(links_of(rows))
		out = []
		for row in rows:
			linked = {
				owners[t, n].owner_company for t, names in links_of([row]).items() for n in names
				if (t, n) in owners and owners[t, n].owner_company
			}
			out.append((row, named and row.get(named), linked))
		yield df, out
