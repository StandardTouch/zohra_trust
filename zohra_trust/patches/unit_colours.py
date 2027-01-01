import frappe

from zohra_trust.utils.units import free_colour


def execute():
	"""Give existing units the colour they already had on screen (alphabetical order)."""
	for name in frappe.get_all("Trust Unit Profile", filters={"colour": ["is", "not set"]}, pluck="name", order_by="name asc"):
		frappe.db.set_value("Trust Unit Profile", name, "colour", free_colour())
