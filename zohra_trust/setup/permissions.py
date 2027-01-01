import frappe


def keep_standard_permissions():
	"""Our Custom DocPerm fixtures must add to ERPNext's permissions, not replace them.

	Once a DocType has any Custom DocPerm, Frappe ignores its standard ones. So copy every
	standard rule whose role and level have no custom rule yet. ERPNext v16 adds some custom
	rules of its own, so "only our rules exist" is not a safe test. To take a standard role's
	access away on a site, untick its rule; a deleted rule comes back on the next migrate.
	"""
	ours = frappe.get_all("Custom DocPerm", {"name": ["like", "zt-%"]}, pluck="parent", distinct=True)
	for doctype in ours:
		have = {(r.role, r.permlevel) for r in frappe.get_all("Custom DocPerm", {"parent": doctype}, ["role", "permlevel"])}
		missing = [r for r in frappe.get_all("DocPerm", {"parent": doctype}, "*") if (r.role, r.permlevel) not in have]
		for rule in missing:
			frappe.new_doc("Custom DocPerm").update(rule).insert(ignore_permissions=True)
		if missing:
			frappe.clear_cache(doctype=doctype)
