import frappe
from frappe.model.document import Document


class SMEKPISettings(Document):
	def validate(self):
		activity = float(self.activity_weight or 0)
		outcome = float(self.outcome_weight or 0)
		if activity < 0 or outcome < 0:
			frappe.throw("Activity Weight and Outcome Weight cannot be negative.")
		if abs((activity + outcome) - 100) > 0.01:
			frappe.throw("Activity Weight and Outcome Weight must add up to 100.")
		if not self.regions:
			frappe.throw("Add daily target points for each region.")
		if not self.points:
			frappe.throw("Add the activity point rows.")

	def on_update(self):
		frappe.cache().delete_value("sme_kpi_policy")
