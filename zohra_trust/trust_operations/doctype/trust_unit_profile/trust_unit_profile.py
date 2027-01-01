import frappe
from frappe import _
from frappe.model.document import Document

from zohra_trust.utils.pricing import usable
from zohra_trust.utils.units import check_colour, free_colour


class TrustUnitProfile(Document):
	def validate(self):
		self.colour = self.colour or free_colour()
		check_colour(self.colour)
		self.check_buying_price_list()
		for row in self.sanctions:
			if row.effective_to and row.effective_to < row.effective_from:
				frappe.throw(_("Row {0}: Effective To is before Effective From").format(row.idx))
			if (row.sanctioned_strength or 0) <= 0:
				frappe.throw(_("Row {0}: Sanctioned Strength must be above zero").format(row.idx))

	def check_buying_price_list(self):
		if not self.unit_buying_price_list:
			return
		if not frappe.db.get_value("Price List", self.unit_buying_price_list, "buying") or not usable(self.unit_buying_price_list, self.company):
			frappe.throw(
				_("{0} is not a buying price list of {1}. Set its company, or mark it shared, on the Price List.").format(
					self.unit_buying_price_list, self.company
				)
			)
