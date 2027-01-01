"""Let staff read their own Employee when Reference Employee is someone else.

User Permissions limited to the employee's own record are also applied to
Employee link fields. Reference Employee points at another staff member, so
the employee could not read their own record. Leave Application then failed
to copy Company and Save stopped on the mandatory Company field.
"""

import frappe


def execute():
	if not frappe.db.exists("Custom Field", "Employee-custom_reference_employee"):
		return

	frappe.db.set_value(
		"Custom Field",
		"Employee-custom_reference_employee",
		"ignore_user_permissions",
		1,
		update_modified=False,
	)
	frappe.clear_cache(doctype="Employee")
