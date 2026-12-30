import frappe
from frappe.model.document import Document


class SMEKPISettings(Document):
	def validate(self):
		if not self.regions:
			frappe.throw("Add daily target points for each region.")
		if not self.points:
			frappe.throw("Add the activity point rows.")

	def on_update(self):
		frappe.cache().delete_value("sme_kpi_policy")
