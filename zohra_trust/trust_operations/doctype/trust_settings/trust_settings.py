import frappe
from frappe import _
from frappe.model.document import Document


class TrustSettings(Document):
	def validate(self):
		if not self.has_value_changed("root_company"):
			return
		# the picker is built from this, so a Principal may edit the rest of the page but not this
		frappe.only_for("System Manager")
		before = self.get_doc_before_save()
		if not self.root_company and before and before.root_company:
			frappe.throw(_("The Parent Company cannot be cleared. Choose another group company instead"))
		if self.root_company and not frappe.db.get_value("Company", self.root_company, "is_group"):
			frappe.throw(_("{0} is not a group company").format(self.root_company))
