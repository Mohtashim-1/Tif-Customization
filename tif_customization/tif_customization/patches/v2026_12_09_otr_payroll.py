import frappe
from frappe import _
from frappe.utils import getdate

from tif_customization.tif_customization.otr_activity_pay import (
	OTR_COMPANY,
	OTR_PAY_COMPONENT,
	is_otr_full_time,
	otr_employees,
)
from tif_customization.tif_customization.page.variable_components.variable_components_roster import (
	field_officer_cycle_dates,
	legacy_field_officer_cycle_dates,
	tif_26th_cycle_dates,
)


def execute():
	if not frappe.db.exists("Company", OTR_COMPANY):
		return
	ensure_activity_salary_component()
	move_november_draft()


def ensure_activity_salary_component():
	if frappe.db.exists("Salary Component", OTR_PAY_COMPONENT):
		return
	account = frappe.db.get_value(
		"Salary Component Account", {"parent": "Basic Salary", "company": OTR_COMPANY}, "account"
	)
	if not account:
		frappe.throw(_("Set the Basic Salary expense account before installing OTR Activity Pay."))
	frappe.get_doc({
		"doctype": "Salary Component",
		"salary_component": OTR_PAY_COMPONENT,
		"salary_component_abbr": "OTRAP",
		"type": "Earning",
		"depends_on_payment_days": 0,
		"is_tax_applicable": frappe.db.get_value("Salary Component", "Basic Salary", "is_tax_applicable"),
		"accounts": [{"company": OTR_COMPANY, "account": account}],
	}).insert(ignore_permissions=True)


def move_november_draft():
	old_start, old_end = legacy_field_officer_cycle_dates(2026, 11)
	new_start, new_end = field_officer_cycle_dates(2026, 11)
	main_start, main_end = tif_26th_cycle_dates(2026, 11)
	company = OTR_COMPANY
	old = dict(company=company, start_date=old_start, end_date=old_end)
	new = dict(company=company, start_date=new_start, end_date=new_end)
	main = dict(company=company, start_date=main_start, end_date=main_end)
	period = frappe.db.get_value(
		"Variable Components Period", old, ["name", "status"], as_dict=True, for_update=True,
	)
	if not period:
		return
	main_status = frappe.db.get_value("Variable Components Period", main, "status", for_update=True)
	if period.status != "Draft" or main_status != "Draft":
		frappe.throw(_("The November Field Officers and main periods must be drafts to move the OTR cycle."))
	if frappe.db.exists("Variable Components Period", new):
		frappe.throw(_("A November 23–22 payroll period already exists. Resolve the two drafts before moving entries."))
	if frappe.db.exists("Salary Slip", dict(company=company, end_date=["in", [old_end, new_end, main_end]], docstatus=["<", 2])):
		frappe.throw(_("The November payroll already has salary slips. Resolve them before moving the OTR draft."))

	staff = {row.name: row for row in otr_employees(company)}
	roster_type = "Variable Components Roster"
	old_rows = frappe.get_all(roster_type, filters=old, fields=["name", "employee", "excluded"])
	if any(row.employee not in staff and not row.excluded for row in old_rows):
		frappe.throw(_("The old draft also contains non-OTR staff. Move the OTR staff separately."))
	part_time = sorted(row.employee for row in old_rows if row.employee in staff
	                   and not is_otr_full_time(staff[row.employee].employment_type))
	for row in old_rows:
		if row.employee not in staff:
			continue
		emp = row.employee
		main_row = frappe.db.get_value(roster_type, dict(main, employee=emp), "name")
		if emp in part_time:
			frappe.db.set_value(roster_type, row.name, {"start_date": new_start, "end_date": new_end})
			if main_row:
				frappe.db.set_value(roster_type, main_row, "excluded", 1)
		elif not row.excluded:
			frappe.db.set_value(roster_type, row.name, "excluded", 1)
			if main_row:
				frappe.db.set_value(roster_type, main_row, "excluded", 0)
			else:
				frappe.get_doc(dict(main, doctype=roster_type, employee=emp, excluded=0)).insert(ignore_permissions=True)

	for source in (old, main):
		for row in frappe.get_all("Variable Components Payment", filters=source, fields=["name", "employee"]):
			if row.employee not in staff:
				continue
			target = new if row.employee in part_time else main
			if source == target:
				continue
			if frappe.db.exists("Variable Components Payment", dict(target, employee=row.employee)):
				frappe.throw(_("Duplicate November payment details for {0}.").format(row.employee))
			frappe.db.set_value("Variable Components Payment", row.name, {
				"start_date": target["start_date"], "end_date": target["end_date"],
			})

	if part_time:
		move_additional_salary(part_time, main_end, new_end)
	p = frappe.get_doc("Variable Components Period", period.name)
	p.start_date, p.end_date = new_start, new_end
	p.period_label = None
	p.save(ignore_permissions=True)

	from tif_customization.tif_customization.page.variable_components.variable_components import (
		_sync_payment_entries_to_net,
		save_payment_details,
	)

	for scope in (new, main):
		entries = frappe.get_all("Variable Components Payment", filters=dict(
			scope, employee=["in", sorted(staff)]),
			fields=["employee", "payment_mode", "bank_name"],
		)
		if entries:
			entries = _sync_payment_entries_to_net(**scope, payment_entries=entries)
			save_payment_details(**scope, entries=entries)


def move_additional_salary(employees, previous_payroll_date, payroll_date):
	rows = frappe.get_all("Additional Salary", filters={
		"employee": ["in", employees], "company": OTR_COMPANY,
		"payroll_date": previous_payroll_date, "docstatus": ["<", 2], "is_recurring": 0,
	}, fields=["name", "employee", "salary_component"])
	for row in rows:
		if frappe.db.exists("Additional Salary", {
			"employee": row.employee, "company": OTR_COMPANY, "salary_component": row.salary_component,
			"payroll_date": ["between", [getdate("2026-10-26"), payroll_date]],
			"docstatus": ["<", 2], "overwrite_salary_structure_amount": 1,
		}):
			frappe.throw(_("Review duplicate November {0} entries for {1}.").format(row.salary_component, row.employee))
		doc = frappe.get_doc("Additional Salary", row.name)
		if doc.docstatus == 0:
			doc.payroll_date = payroll_date
			doc.save(ignore_permissions=True)
			continue
		amended = frappe.copy_doc(doc)
		doc.flags.ignore_permissions = True
		doc.cancel()
		amended.amended_from = doc.name
		amended.payroll_date = payroll_date
		amended.insert(ignore_permissions=True)
		amended.flags.ignore_permissions = True
		amended.submit()
