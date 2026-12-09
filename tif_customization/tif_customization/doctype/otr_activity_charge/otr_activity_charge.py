import frappe
from frappe import _
from frappe.model.document import Document


def activity_types():
	field = frappe.get_meta("Field Visit").get_field("type")
	return [option.strip() for option in (field.options or "").splitlines() if option.strip()]


class OTRActivityCharge(Document):
	def validate(self):
		if self.activity_type not in activity_types():
			frappe.throw(_("Select a Field Visit activity type."))
		self.currency = frappe.db.get_value("Company", self.company, "default_currency")


def on_doctype_update():
	frappe.db.add_unique("OTR Activity Charge", ["company", "activity_type", "effective_from"])
