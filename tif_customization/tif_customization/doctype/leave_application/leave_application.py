import frappe
from frappe.utils import getdate, flt, cint
from datetime import date
import datetime


EXEMPT_ROLES = {"HR Manager", "HR User", "System Manager"}
ACCRUAL_EMPLOYMENT_TYPES = {"Full Time -  (Permanent)", "Full Time (Probation)"}
LEAVE_HR_ASSIGNEES = frozenset(
	{
		"shahid.khan@tif.edu.pk",
		"anas.khan@tif.edu.pk",
	}
)
LEAVE_HR_OBSERVERS = LEAVE_HR_ASSIGNEES

LEAVE_REJECTED_WORKFLOW_STATES = frozenset(
	{
		"Rejected",
		"Rejected by Leave Approver",
		"Rejected by HR",
	}
)

WORKFLOW_ASSIGNMENT_STAGE = {
	"Request For Leave Approver Approval": "leave_approver",
	"Request for HR Approval": "hr",
}
_NORMALIZED_ASSIGNMENT_STAGE = {
	state.strip().lower(): stage for state, stage in WORKFLOW_ASSIGNMENT_STAGE.items()
}


def payroll_months_between(start: date, end: date) -> int:
	"""Returns number of 26th-to-25th periods between start and end (inclusive)."""
	if end < start:
		return 0

	period_start = start
	months = 1
	while True:
		if period_start.month == 12:
			next_period_start = date(period_start.year + 1, 1, 26)
		else:
			next_period_start = date(period_start.year, period_start.month + 1, 26)

		if end < next_period_start:
			break

		months += 1
		period_start = next_period_start

	return months


def get_accrued_leaves(
	total_leaves: float,
	allocation_from_date: date,
	allocation_to_date: date,
	reference_date: date,
) -> float:
	"""Calculates accrued leaves by payroll cycles (26th-to-25th)."""
	if reference_date < allocation_from_date:
		return 0.0

	effective_reference_date = min(reference_date, allocation_to_date)
	months_total = payroll_months_between(allocation_from_date, allocation_to_date) or 1
	leave_per_period = flt(total_leaves) / months_total
	months_passed = payroll_months_between(allocation_from_date, effective_reference_date)
	months_passed = max(0, min(months_passed, months_total))
	accrued = months_passed * leave_per_period
	return min(flt(total_leaves), flt(accrued))


def snap_leave_display(value) -> float:
	"""Half-day display: 1st decimal > 5 → .5; otherwise whole number."""
	v = flt(value)
	sign = -1 if v < 0 else 1
	abs_v = abs(v)
	integer = int(abs_v)
	first_decimal = int((abs_v - integer) * 10 + 1e-9)

	snapped = float(integer)
	if first_decimal > 5 or first_decimal == 5:
		snapped = integer + 0.5

	return sign * snapped


def format_leave_qty(value) -> float:
	"""Snap to half-day increments and round to 1 decimal for UI."""
	return flt(snap_leave_display(value), 1)


def is_accrual_restricted_employee(employee: str) -> bool:
	employment_type = frappe.db.get_value("Employee", employee, "employment_type")
	return employment_type in ACCRUAL_EMPLOYMENT_TYPES


def _can_use_leave_employee(employee):
	"""Same staff a user may pick on Leave Application: self, approver team, or HR."""
	if not employee or not frappe.db.exists("Employee", employee):
		return False
	user = frappe.session.user
	roles = set(frappe.get_roles(user))
	if user == "Administrator" or roles & {"HR Manager", "HR User", "System Manager"}:
		return True
	row = frappe.db.get_value("Employee", employee, ["user_id", "leave_approver"], as_dict=True)
	return bool(row and (row.user_id == user or row.leave_approver == user))


@frappe.whitelist()
def get_leave_employee_details(employee):
	"""Return company and related fields even when User Permissions block reading Employee.

	Leave Application copies Company from Employee. Some staff cannot read their own
	Employee record because reports_to or a reference employee is outside their
	User Permission, so the form stays blank and Save fails on Company.
	"""
	if not _can_use_leave_employee(employee):
		frappe.throw(frappe._("Not permitted to use this employee on a Leave Application."), frappe.PermissionError)
	return frappe.db.get_value(
		"Employee",
		employee,
		["company", "designation", "department", "employee_name"],
		as_dict=True,
	)


def set_leave_company(doc, method=None):
	if not doc.employee:
		return
	details = frappe.db.get_value(
		"Employee",
		doc.employee,
		["company", "department", "employee_name"],
		as_dict=True,
	)
	if not details:
		return
	if not doc.company and details.company:
		doc.company = details.company
	if not doc.department and details.department:
		doc.department = details.department
	if not doc.employee_name and details.employee_name:
		doc.employee_name = details.employee_name


@frappe.whitelist()
def leave_apply_on_probabe_base(doc, method):
	# Skip restriction for HR/System Manager roles.
	current_user_roles = set(frappe.get_roles(frappe.session.user))
	if current_user_roles & EXEMPT_ROLES:
		return

	if not is_accrual_restricted_employee(doc.employee):
		return

	allocation = frappe.db.get_value(
		"Leave Allocation",
		{
			"employee": doc.employee,
			"leave_type": doc.leave_type,
			"docstatus": 1,
			"from_date": ["<=", doc.from_date],
			"to_date": [">=", doc.to_date],
		},
		["from_date", "to_date", "total_leaves_allocated"],
	)
	if not allocation:
		frappe.throw("No leave allocation found for this leave type and period.")

	from_date, to_date, total_leaves = allocation
	from_date = getdate(from_date)
	to_date = getdate(to_date)
	application_date = getdate(doc.from_date)
	accrued_leaves = get_accrued_leaves(total_leaves, from_date, to_date, application_date)

	leaves_taken = frappe.db.sql(
		"""
		SELECT SUM(total_leave_days)
		FROM `tabLeave Application`
		WHERE employee = %s
			AND leave_type = %s
			AND docstatus = 1
			AND from_date >= %s
			AND to_date <= %s
			AND name != %s
		""",
		(doc.employee, doc.leave_type, from_date, to_date, doc.name),
	)[0][0] or 0

	applying_for = flt(doc.total_leave_days)
	allowed_remaining = flt(accrued_leaves) - flt(leaves_taken)

	if (flt(leaves_taken) + applying_for) > flt(accrued_leaves):
		frappe.throw(
			f"You can only apply for {allowed_remaining:.2f} more {doc.leave_type} as per monthly accrual."
		)


def get_leaves_pending_approval_for_period(
	employee: str, leave_type: str, from_date: datetime.date, to_date: datetime.date
) -> float:
	"""Returns leaves that are pending for approval - Fixed version to avoid dict field error"""
	result = frappe.db.sql(
		"""
		SELECT SUM(total_leave_days) as leaves
		FROM `tabLeave Application`
		WHERE employee = %(employee)s
			AND leave_type = %(leave_type)s
			AND status = 'Open'
			AND (
				(from_date BETWEEN %(from_date)s AND %(to_date)s)
				OR (to_date BETWEEN %(from_date)s AND %(to_date)s)
			)
		""",
		{
			"employee": employee,
			"leave_type": leave_type,
			"from_date": from_date,
			"to_date": to_date,
		},
		as_dict=True,
	)
	return flt(result[0].get("leaves")) if result and result[0].get("leaves") else 0.0


@frappe.whitelist()
def get_leave_details(employee, date, for_salary_slip=False):
	"""Override get_leave_details to use fixed get_leaves_pending_approval_for_period"""
	from hrms.hr.doctype.leave_application.leave_application import (
		get_leave_allocation_records,
		get_leave_balance_on,
		get_leaves_for_period,
	)
	
	allocation_records = get_leave_allocation_records(employee, date)
	leave_allocation = {}
	is_restricted_employee = is_accrual_restricted_employee(employee)
	reference_date = getdate(date)

	for d in allocation_records:
		allocation = allocation_records.get(d, frappe._dict())
		to_date = date if for_salary_slip else allocation.to_date
		remaining_leaves = get_leave_balance_on(
			employee,
			d,
			date,
			to_date=to_date,
			consider_all_leaves_in_the_allocation_period=False if for_salary_slip else True,
		)

		leaves_taken = get_leaves_for_period(employee, d, allocation.from_date, to_date) * -1
		# Use the fixed version from this module
		leaves_pending = get_leaves_pending_approval_for_period(employee, d, allocation.from_date, to_date)
		expired_leaves = allocation.total_leaves_allocated - (remaining_leaves + leaves_taken)
		accrued_leaves = (
			get_accrued_leaves(
				allocation.total_leaves_allocated,
				getdate(allocation.from_date),
				getdate(allocation.to_date),
				reference_date,
			)
			if is_restricted_employee
			else flt(allocation.total_leaves_allocated)
		)
		# Gross: leave "earned" under the accrual rule up to reference_date (before subtracting use).
		# This can equal "Available Leaves" by coincidence; it is not the same as ledger balance.
		leave_allowed_as_per_accrual = max(0, accrued_leaves)
		# Net under accrual: gross accrued minus approved use and open drafts (matches submit check).
		available_leaves_as_per_accrual = max(
			0.0,
			flt(leave_allowed_as_per_accrual) - flt(leaves_taken) - flt(leaves_pending),
		)

		leave_allocation[d] = {
			"total_leaves": format_leave_qty(allocation.total_leaves_allocated),
			"expired_leaves": format_leave_qty(expired_leaves) if expired_leaves > 0 else 0,
			"leaves_taken": format_leave_qty(leaves_taken),
			"leaves_pending_approval": format_leave_qty(leaves_pending),
			"leave_allowed_as_per_accrual": format_leave_qty(leave_allowed_as_per_accrual),
			"available_leaves_as_per_accrual": format_leave_qty(available_leaves_as_per_accrual),
			"remaining_leaves": format_leave_qty(remaining_leaves),
		}

	# is used in set query
	lwp = frappe.get_list("Leave Type", filters={"is_lwp": 1}, pluck="name")

	return {
		"leave_allocation": leave_allocation,
		"leave_balance": leave_allocation,
		"lwps": lwp,
	}


def get_leave_allocation_for_print(employee, date):
	"""Jinja-safe helper for Print Format to fetch leave allocation rows."""
	if not employee:
		return {}

	response = get_leave_details(employee=employee, date=date)
	return (response or {}).get("leave_allocation", {})


def _cleanup_other_open_todos(doctype: str, name: str, keep_users: set[str] | None):
	"""Cancel any other open ToDos for this document except keep_users."""
	if not name:
		return

	filters = {
		"reference_type": doctype,
		"reference_name": name,
		"status": "Open",
	}

	other_todos = frappe.get_all("ToDo", filters=filters, fields=["name", "allocated_to"])
	if not other_todos:
		return

	keep_users = keep_users or set()
	for todo in other_todos:
		if todo.allocated_to not in keep_users:
			frappe.db.set_value("ToDo", todo.name, "status", "Cancelled", update_modified=False)


def _close_all_todos(doctype: str, name: str):
	if not name:
		return
	frappe.db.sql(
		"""
		UPDATE `tabToDo`
		SET status='Closed'
		WHERE reference_type=%s AND reference_name=%s AND status='Open'
		""",
		(doctype, name),
	)


def sync_leave_approver_todo(doc, method=None):
	"""Assign current workflow step; HR observers keep read access throughout."""
	if getattr(doc, "status", None) == "Cancelled" or cint(doc.docstatus) == 2:
		_close_all_todos(doc.doctype, doc.name)
		return

	workflow_state = (getattr(doc, "workflow_state", "") or "").strip()
	if workflow_state in LEAVE_REJECTED_WORKFLOW_STATES or (getattr(doc, "status", "") or "").strip() == "Rejected":
		return

	if cint(doc.docstatus) == 1:
		return

	_share_with_hr_observers(doc)

	leave_approver = getattr(doc, "leave_approver", None)
	assignees = _get_leave_application_assignees(doc, leave_approver)
	assignees = {user for user in assignees if user and frappe.db.exists("User", user)}
	if not assignees:
		return

	from frappe.desk.form.assign_to import add as add_assignment

	description = f"Leave Application {doc.name} requires your action ({workflow_state or 'Pending'})."
	for user in assignees:
		if frappe.get_all(
			"ToDo",
			filters={
				"reference_type": doc.doctype,
				"reference_name": doc.name,
				"allocated_to": user,
				"status": "Open",
			},
			limit=1,
		):
			continue

		add_assignment(
			{
				"assign_to": [user],
				"doctype": doc.doctype,
				"name": doc.name,
				"description": description,
				"priority": "High",
			},
			ignore_permissions=True,
		)


def prevent_non_hr_submit(doc, method=None):
	"""Only HR Manager / HR User may document-submit (final Approved docstatus=1).

	Employees still use workflow Action → Submit from Draft (docstatus stays 0).
	"""
	if frappe.flags.in_install or frappe.flags.in_patch or frappe.flags.in_migrate:
		return

	roles = set(frappe.get_roles(frappe.session.user))
	if roles & {"HR Manager", "HR User", "System Manager", "Administrator"}:
		return

	frappe.throw(
		frappe._("Only HR Manager or HR User can submit Leave Applications."),
		frappe.PermissionError,
	)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def employee_query(doctype, txt, searchfield, start, page_len, filters):
	"""Employees the current user may pick on Leave Application (self + approver team)."""
	user = frappe.session.user
	roles = set(frappe.get_roles(user))
	txt = (txt or "").strip()
	like = f"%{txt}%"

	if roles & {"HR Manager", "HR User", "System Manager", "Administrator"}:
		return frappe.db.sql(
			f"""
			SELECT name, employee_name
			FROM `tabEmployee`
			WHERE status = 'Active'
				AND ({searchfield} LIKE %(txt)s OR employee_name LIKE %(txt)s OR name LIKE %(txt)s)
			ORDER BY employee_name
			LIMIT %(start)s, %(page_len)s
			""",
			{"txt": like, "start": start, "page_len": page_len},
		)

	return frappe.db.sql(
		"""
		SELECT name, employee_name
		FROM `tabEmployee`
		WHERE status = 'Active'
			AND (
				user_id = %(user)s
				OR leave_approver = %(user)s
			)
			AND (
				name LIKE %(txt)s
				OR employee_name LIKE %(txt)s
				OR IFNULL(user_id, '') LIKE %(txt)s
			)
		ORDER BY
			CASE WHEN user_id = %(user)s THEN 0 ELSE 1 END,
			employee_name
		LIMIT %(start)s, %(page_len)s
		""",
		{"user": user, "txt": like, "start": start, "page_len": page_len},
	)


def _share_with_hr_observers(doc):
	for user in LEAVE_HR_OBSERVERS:
		if not user or not frappe.db.exists("User", user):
			continue
		frappe.share.add(doc.doctype, doc.name, user, read=1, write=0, share=0, notify=0)


def _get_assignment_stage(workflow_state):
	return _NORMALIZED_ASSIGNMENT_STAGE.get((workflow_state or "").strip().lower())


def _get_leave_application_assignees(doc, leave_approver=None):
	"""Resolve users for the current Leave Application workflow step."""
	stage = _get_assignment_stage(getattr(doc, "workflow_state", None))
	if stage == "hr":
		return set(LEAVE_HR_ASSIGNEES)
	if stage == "leave_approver":
		return {leave_approver} if leave_approver else set()
	return set()
