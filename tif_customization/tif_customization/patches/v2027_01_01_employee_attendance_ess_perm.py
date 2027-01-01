"""Grant Employee read access to Employee Attendance for ESS."""

import frappe
from frappe.permissions import add_permission, update_permission_property


def execute():
	if not frappe.db.exists("DocType", "Employee Attendance"):
		return

	# Custom DocPerm fully replaces standard DocPerm. Keep Employee in that set.
	if frappe.db.exists("Custom DocPerm", {"parent": "Employee Attendance"}):
		if not frappe.db.exists(
			"Custom DocPerm",
			{"parent": "Employee Attendance", "role": "Employee", "permlevel": 0, "if_owner": 0},
		):
			add_permission("Employee Attendance", "Employee", 0)

		for prop, value in (
			("read", 1),
			("select", 1),
			("print", 1),
			("report", 1),
			("write", 0),
			("create", 0),
			("delete", 0),
		):
			update_permission_property("Employee Attendance", "Employee", 0, prop, value)

	frappe.clear_cache(doctype="Employee Attendance")
