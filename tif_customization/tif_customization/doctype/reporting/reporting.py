# Copyright (c) 2026, mohtashim and contributors
# For license information, please see license.txt

from collections import Counter, defaultdict
import json

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, cint, flt, getdate, today


class Reporting(Document):
	pass


def get_permission_query_conditions(user=None):
	"""List view: own reports + User Permission team (reported_by / owner)."""
	user = user or frappe.session.user
	if not user or user == "Administrator":
		return None
	if _can_view_all_reports_for(user):
		return None

	permitted = _permitted_reported_by_users(user)
	if permitted is None:
		return None
	users = sorted(u for u in permitted if u)
	if not users:
		return f"(`tabReporting`.`owner` = {frappe.db.escape(user)})"

	in_list = ", ".join(frappe.db.escape(u) for u in users)
	return f"""(
		`tabReporting`.`owner` IN ({in_list})
		OR `tabReporting`.`reported_by` IN ({in_list})
	)"""


def has_permission(doc, ptype=None, user=None):
	"""Document access: managers all; others own or permitted reported_by."""
	user = user or frappe.session.user
	if not user or user == "Administrator":
		return True
	if _can_view_all_reports_for(user):
		return True

	permitted = _permitted_reported_by_users(user)
	if permitted is None:
		return True

	owner = (getattr(doc, "owner", None) or "").strip()
	reported = (getattr(doc, "reported_by", None) or "").strip()
	if reported in ("", "frappe.session.user"):
		reported = owner
	return owner in permitted or reported in permitted


def _can_view_all_reports_for(user=None):
	user = user or frappe.session.user
	user_roles = set(frappe.get_roles(user))
	return bool(user_roles & {"System Manager", "COO", "Staff Reporting Manager"})


def _can_view_all_reports():
	return _can_view_all_reports_for(frappe.session.user)


def _employee_for_user(user):
	"""Resolve Employee name for a login user."""
	user = (user or "").strip()
	if not user:
		return None
	return (
		frappe.db.get_value("Employee", {"user_id": user}, "name")
		or frappe.db.get_value("Employee", {"company_email": user}, "name")
	)


def _subordinate_user_ids(user):
	"""All nested subordinates' User IDs (Employee.reports_to tree)."""
	manager_emp = _employee_for_user(user)
	if not manager_emp:
		return set()

	to_visit = [manager_emp]
	seen_emps = {manager_emp}
	sub_emps = set()
	while to_visit:
		current = to_visit.pop()
		children = frappe.get_all(
			"Employee",
			filters={"reports_to": current},
			pluck="name",
		)
		for child in children:
			if child in seen_emps:
				continue
			seen_emps.add(child)
			sub_emps.add(child)
			to_visit.append(child)

	if not sub_emps:
		return set()

	users = set()
	for emp in frappe.get_all(
		"Employee",
		filters={"name": ["in", list(sub_emps)]},
		fields=["user_id", "company_email"],
	):
		uid = (emp.user_id or emp.company_email or "").strip()
		if uid:
			users.add(uid)
	return users


def _permitted_reported_by_users(user=None):
	"""Users whose daily Reporting the session user may view.

	- Staff Reporting Manager / COO / System Manager → None (unrestricted)
	- Else: self + reports_to subordinates + User Permissions (User / Employee)
	"""
	user = (user or frappe.session.user or "").strip()
	if not user or user == "Guest":
		return {user} if user else set()
	if _can_view_all_reports_for(user):
		return None

	allowed = {user}
	allowed.update(_subordinate_user_ids(user))

	for row in frappe.get_all(
		"User Permission",
		filters={"user": user, "allow": "User"},
		fields=["for_value"],
	):
		if row.for_value:
			allowed.add(row.for_value.strip())

	emp_ids = [
		row.for_value
		for row in frappe.get_all(
			"User Permission",
			filters={"user": user, "allow": "Employee"},
			fields=["for_value"],
		)
		if row.for_value
	]
	if emp_ids:
		for emp in frappe.get_all(
			"Employee",
			filters={"name": ["in", emp_ids]},
			fields=["user_id", "company_email"],
		):
			uid = (emp.user_id or emp.company_email or "").strip()
			if uid:
				allowed.add(uid)
	return allowed


def _permission_payload(can_view_all, permitted_users):
	"""Flags for Reporting Report UI (employee filter lock / allowed users)."""
	if can_view_all or permitted_users is None:
		return {
			"can_view_all": True,
			"can_select_team": True,
			"permitted_users": [],
		}
	users = sorted(u for u in permitted_users if u)
	return {
		"can_view_all": False,
		"can_select_team": len(users) > 1,
		"permitted_users": users,
	}


def _resolved_reported_by_sql():
	return """CASE
		WHEN r.reported_by = 'frappe.session.user' OR IFNULL(r.reported_by, '') = '' THEN r.owner
		ELSE r.reported_by
	END"""


def _get_user_department_map(users):
	users = sorted({u for u in users if u})
	if not users:
		return {}

	rows = frappe.db.sql(
		"""
		SELECT e.user_id AS user, e.department
		FROM `tabEmployee` e
		WHERE e.user_id IN %(users)s
			AND IFNULL(e.user_id, '') != ''
		""",
		{"users": users},
		as_dict=True,
	)
	return {row.user: (row.department or _("Unassigned")) for row in rows}


def _get_users_for_section(section):
	if not section:
		return []
	return frappe.get_all(
		"Employee",
		filters={"department": section, "user_id": ["is", "set"]},
		pluck="user_id",
	)


def _build_section_users_wise(rows):
	users = {row.get("reported_by") for row in rows if row.get("reported_by")}
	user_names = {
		u.name: (u.full_name or u.name)
		for u in frappe.get_all("User", filters={"name": ["in", list(users)]}, fields=["name", "full_name"])
	} if users else {}
	department_map = _get_user_department_map(users)

	user_stats = {}
	for row in rows:
		user = row.get("reported_by")
		if not user:
			continue
		stats = user_stats.setdefault(
			user,
			{
				"user": user,
				"user_name": user_names.get(user) or user,
				"section": department_map.get(user, _("Unassigned")),
				"report_names": set(),
				"total_tasks": 0,
				"completed_tasks": 0,
			},
		)
		stats["report_names"].add(row.get("name"))
		if row.get("task_status"):
			stats["total_tasks"] += 1
			if row.get("task_status") == "Done":
				stats["completed_tasks"] += 1

	sections = {}
	for stats in user_stats.values():
		section = stats["section"]
		section_data = sections.setdefault(
			section,
			{"section": section, "total_reports": 0, "total_tasks": 0, "users": []},
		)
		user_row = {
			"user": stats["user"],
			"user_name": stats["user_name"],
			"total_reports": len(stats["report_names"]),
			"total_tasks": stats["total_tasks"],
			"completed_tasks": stats["completed_tasks"],
		}
		section_data["users"].append(user_row)
		section_data["total_reports"] += user_row["total_reports"]
		section_data["total_tasks"] += user_row["total_tasks"]

	section_list = []
	for section_data in sections.values():
		section_data["users"] = sorted(
			section_data["users"],
			key=lambda item: (-item["total_reports"], item["user_name"].lower()),
		)
		section_data["active_users"] = len(section_data["users"])
		section_list.append(section_data)

	return sorted(section_list, key=lambda item: (-item["total_reports"], item["section"].lower()))


# Special Education Services (Mehmoodabad) — same departments as HR Dashboard.
MEHMOODABAD_DEPARTMENTS = (
	"Special Education Services - TIF",
)


def _is_skipped_employment_type(employment_type):
	"""Contract staff and part-timers are not expected to file daily Reporting."""
	text = (employment_type or "").lower()
	return "part time" in text or "part-time" in text or "contract" in text


def _is_mehmoodabad_staff(emp):
	dept = (emp.get("department") or "").strip()
	if dept in MEHMOODABAD_DEPARTMENTS:
		return True
	branch = (emp.get("branch") or "").lower()
	return "mehmoodabad" in branch


def _gazetted_holiday_dates(from_date, to_date):
	"""Public holidays (weekly_off=0) from holiday lists used by active employees."""
	if not from_date or not to_date:
		return set()
	lists = {
		row
		for row in frappe.get_all(
			"Employee",
			filters={"status": "Active", "holiday_list": ["is", "set"]},
			pluck="holiday_list",
		)
		if row
	}
	if not lists:
		return set()
	rows = frappe.db.sql(
		"""
		SELECT DISTINCT holiday_date
		FROM `tabHoliday`
		WHERE parent IN %(lists)s
			AND holiday_date BETWEEN %(start)s AND %(end)s
			AND IFNULL(weekly_off, 0) = 0
		""",
		{"lists": list(lists), "start": from_date, "end": to_date},
	)
	return {getdate(row[0]) for row in rows if row and row[0]}


def _leave_dates_by_employee(from_date, to_date, employee_ids):
	"""Approved leave days keyed by employee, within the report range."""
	out = defaultdict(set)
	if not from_date or not to_date or not employee_ids:
		return out
	if not frappe.db.table_exists("Leave Application"):
		return out
	rows = frappe.db.sql(
		"""
		SELECT employee, from_date, to_date
		FROM `tabLeave Application`
		WHERE docstatus = 1
			AND status = 'Approved'
			AND employee IN %(employees)s
			AND from_date <= %(to_date)s
			AND to_date >= %(from_date)s
			AND IFNULL(from_date, '') != ''
			AND IFNULL(to_date, '') != ''
		""",
		{"employees": list(employee_ids), "from_date": from_date, "to_date": to_date},
		as_dict=True,
	)
	start = getdate(from_date)
	end = getdate(to_date)
	for row in rows:
		if not row.employee:
			continue
		cur = getdate(row.from_date)
		leave_end = getdate(row.to_date)
		if cur < start:
			cur = start
		if leave_end > end:
			leave_end = end
		while cur <= leave_end:
			out[row.employee].add(cur)
			cur = add_days(cur, 1)
	return out


def _working_dates(from_date, to_date):
	"""Mon–Sat dates in range, excluding Sunday, gazetted holidays, and today onward.

	Daily reports are entered at day end, so today is not yet expected.
	"""
	if not from_date or not to_date:
		return []
	start = getdate(from_date)
	end = getdate(to_date)
	# Cap at yesterday — staff submit reports at close of day
	cutoff = add_days(getdate(today()), -1)
	if end > cutoff:
		end = cutoff
	if start > end:
		return []
	holidays = _gazetted_holiday_dates(start, end)
	dates = []
	cur = start
	while cur <= end:
		if cur.weekday() != 6 and cur not in holidays:  # Sunday + gazetted holidays
			dates.append(cur)
		cur = add_days(cur, 1)
	return dates


def _field_officer_skip_ids():
	"""Employees / users who report via Field Visit, not daily Reporting."""
	employees = set()
	users = set()
	if frappe.db.exists("DocType", "Field Officer"):
		for row in frappe.get_all(
			"Field Officer",
			filters={"status": "Active"},
			fields=["employee", "user"],
		):
			if row.employee:
				employees.add(row.employee)
			if row.user:
				users.add(row.user)
	return employees, users


def _resolved_employee_user(emp):
	"""Login used for daily Reporting: Employee User ID, else company email."""
	return (emp.get("user_id") or emp.get("company_email") or "").strip()


# Employees who are not expected to file daily Reporting.
EXEMPT_EMPLOYEES = {
	"HR-EMP-00058",  # Shahid Khan
}


def _expected_reporting_employees(section=None, employee_user=None):
	filters = {"status": "Active"}
	if section:
		filters["department"] = section
	or_filters = None
	if employee_user:
		or_filters = {"user_id": employee_user, "company_email": employee_user}
	rows = frappe.get_all(
		"Employee",
		filters=filters,
		or_filters=or_filters,
		fields=[
			"name",
			"employee_name",
			"user_id",
			"company_email",
			"department",
			"branch",
			"employment_type",
			"date_of_joining",
			"relieving_date",
		],
	)
	for emp in rows:
		emp.user_id = _resolved_employee_user(emp)
	user_ids = [r.user_id for r in rows if r.user_id]
	enabled = set()
	if user_ids:
		enabled = set(
			frappe.get_all(
				"User",
				filters={"name": ["in", user_ids], "enabled": 1},
				pluck="name",
			)
		)
	skip_employees, skip_users = _field_officer_skip_ids()
	return [
		r
		for r in rows
		if r.user_id
		and r.user_id in enabled
		and r.name not in skip_employees
		and r.name not in EXEMPT_EMPLOYEES
		and r.user_id not in skip_users
		and not _is_mehmoodabad_staff(r)
		and not _is_skipped_employment_type(r.employment_type)
	]


def _reported_dates_by_user(from_date, to_date):
	reported_by_sql = _resolved_reported_by_sql()
	rows = frappe.db.sql(
		f"""
		SELECT DISTINCT
			r.posting_date,
			{reported_by_sql} AS reported_by
		FROM `tabReporting` r
		WHERE r.docstatus < 2
			AND r.posting_date >= %(from_date)s
			AND r.posting_date <= %(to_date)s
			AND IFNULL(r.posting_date, '') != ''
		""",
		{"from_date": from_date, "to_date": to_date},
		as_dict=True,
	)
	by_user = defaultdict(set)
	for row in rows:
		if row.reported_by and row.posting_date:
			by_user[row.reported_by].add(getdate(row.posting_date))
	return by_user


def _missing_report_payload(from_date, to_date, section=None, employee_user=None):
	working_dates = _working_dates(from_date, to_date)
	empty = {
		"employee_count": 0,
		"working_days": cint(len(working_dates)),
		"expected_employees": 0,
		"employees": [],
	}
	if not working_dates:
		return empty

	employees = _expected_reporting_employees(section=section, employee_user=employee_user)
	reported = _reported_dates_by_user(working_dates[0], working_dates[-1])
	on_leave = _leave_dates_by_employee(
		working_dates[0], working_dates[-1], [emp.name for emp in employees]
	)
	missing_rows = []
	for emp in employees:
		join = getdate(emp.date_of_joining) if emp.date_of_joining else None
		relieve = getdate(emp.relieving_date) if emp.relieving_date else None
		have = reported.get(emp.user_id) or set()
		leave_days = on_leave.get(emp.name) or set()
		missed = []
		for d in working_dates:
			if join and d < join:
				continue
			if relieve and d > relieve:
				continue
			if d in leave_days:
				continue
			if d not in have:
				missed.append(str(d))
		if not missed:
			continue
		missing_rows.append(
			{
				"employee": emp.name,
				"employee_name": emp.employee_name or emp.name,
				"user": emp.user_id,
				"department": emp.department or _("Unassigned"),
				"missing_days": cint(len(missed)),
				"missing_dates": missed,
			}
		)

	missing_rows.sort(key=lambda r: (-r["missing_days"], (r["employee_name"] or "").lower()))
	return {
		"employee_count": cint(len(missing_rows)),
		"working_days": cint(len(working_dates)),
		"expected_employees": cint(len(employees)),
		"employees": missing_rows,
	}


@frappe.whitelist()
def get_reporting_dashboard_data(
	from_date=None, to_date=None, employee=None, section=None, status=None, work_type=None, for_export=0
):
	if not frappe.has_permission("Reporting", "read"):
		frappe.throw(_("You are not permitted to view Reporting data."))

	if from_date:
		from_date = getdate(from_date)
	if to_date:
		to_date = getdate(to_date)
	if from_date and to_date and from_date > to_date:
		frappe.throw(_("From Date cannot be after To Date."))

	can_view_all = _can_view_all_reports()
	permitted_users = _permitted_reported_by_users()
	# Non-managers: only self + users granted via User Permission.
	if not can_view_all:
		employee = (employee or "").strip() or None
		if employee and permitted_users is not None and employee not in permitted_users:
			frappe.throw(_("You are not permitted to view daily reporting for this user."))
		if not employee and permitted_users is not None and len(permitted_users) == 1:
			employee = frappe.session.user

	conditions = ["r.docstatus < 2"]
	params = {}

	if from_date:
		conditions.append("r.posting_date >= %(from_date)s")
		params["from_date"] = from_date
	if to_date:
		conditions.append("r.posting_date <= %(to_date)s")
		params["to_date"] = to_date
	if employee:
		conditions.append(
			"""(
				r.reported_by = %(employee)s
				OR (
					(r.reported_by = 'frappe.session.user' OR IFNULL(r.reported_by, '') = '')
					AND r.owner = %(employee)s
				)
			)"""
		)
		params["employee"] = employee
	elif not can_view_all and permitted_users is not None:
		conditions.append(
			f"""(
				{_resolved_reported_by_sql()} IN %(permitted_users)s
				OR (
					(r.reported_by = 'frappe.session.user' OR IFNULL(r.reported_by, '') = '')
					AND r.owner IN %(permitted_users)s
				)
			)"""
		)
		params["permitted_users"] = tuple(permitted_users) or (frappe.session.user,)
	if status:
		conditions.append("sr.status = %(status)s")
		params["status"] = status
	if work_type:
		conditions.append("sr.work_type = %(work_type)s")
		params["work_type"] = work_type
	if section:
		section_users = _get_users_for_section(section)
		if not section_users:
			empty_missing = _missing_report_payload(from_date, to_date, section=section, employee_user=employee)
			return {
				**_permission_payload(can_view_all, permitted_users),
				"rows": [],
				"kpis": {
					"total_reports": 0,
					"total_tasks": 0,
					"completed_tasks": 0,
					"completion_rate": 0,
					"active_employees": 0,
				},
				"charts": {
					"status": {"labels": [], "values": []},
					"work_type": {"labels": [], "values": []},
					"daily_trend": {"labels": [], "values": []},
				},
				"section_users_wise": [],
				"missing_reports": empty_missing,
			}
		conditions.append(f"{_resolved_reported_by_sql()} IN %(section_users)s")
		params["section_users"] = tuple(section_users)

	reported_by_sql = _resolved_reported_by_sql()
	condition_sql = " AND ".join(conditions)
	data = frappe.db.sql(
		f"""
		SELECT
			r.name,
			r.posting_date,
			r.posting_time,
			{reported_by_sql} AS reported_by,
			r.description,
			r.docstatus,
			sr.work_type,
			sr.activity,
			sr.status AS task_status,
			sr.start_time,
			sr.end_time
		FROM `tabReporting` r
		LEFT JOIN `tabReporting Staff Report` sr
			ON sr.parent = r.name
			AND sr.parenttype = 'Reporting'
		WHERE {condition_sql}
		ORDER BY r.posting_date DESC, r.posting_time DESC, r.modified DESC
		{"" if cint(for_export) else "LIMIT 500"}
		""",
		params,
		as_dict=True,
	)

	report_names = set()
	employees = set()
	status_counter = Counter()
	work_type_counter = Counter()
	date_counter = defaultdict(int)
	total_tasks = 0
	completed_tasks = 0

	for row in data:
		report_names.add(row.name)
		if row.reported_by:
			employees.add(row.reported_by)
		if row.task_status:
			total_tasks += 1
			status_counter[row.task_status] += 1
			if row.task_status == "Done":
				completed_tasks += 1
		if row.work_type:
			work_type_counter[row.work_type] += 1
		if row.posting_date:
			date_counter[str(row.posting_date)] += 1

	trend_dates = sorted(date_counter.keys())
	trend_counts = [date_counter[d] for d in trend_dates]
	completion_rate = flt((completed_tasks / total_tasks) * 100, 2) if total_tasks else 0
	section_users_wise = _build_section_users_wise(data)
	missing_reports = _missing_report_payload(
		from_date, to_date, section=section, employee_user=employee
	)

	return {
		**_permission_payload(can_view_all, permitted_users),
		"rows": data,
		"section_users_wise": section_users_wise,
		"missing_reports": missing_reports,
		"kpis": {
			"total_reports": cint(len(report_names)),
			"total_tasks": cint(total_tasks),
			"completed_tasks": cint(completed_tasks),
			"completion_rate": completion_rate,
			"active_employees": cint(len(employees)),
		},
		"charts": {
			"status": {
				"labels": list(status_counter.keys()),
				"values": list(status_counter.values()),
			},
			"work_type": {
				"labels": list(work_type_counter.keys()),
				"values": list(work_type_counter.values()),
			},
			"daily_trend": {
				"labels": trend_dates,
				"values": trend_counts,
			},
		},
	}


def _parse_export_filters(filters=None, **kwargs):
	if isinstance(filters, str):
		try:
			filters = json.loads(filters) or {}
		except Exception:
			filters = {}
	filters = filters or {}
	return {
		"from_date": filters.get("from_date") or kwargs.get("from_date"),
		"to_date": filters.get("to_date") or kwargs.get("to_date"),
		"employee": filters.get("employee") or kwargs.get("employee"),
		"section": filters.get("section") or kwargs.get("section"),
		"status": filters.get("status") or kwargs.get("status"),
		"work_type": filters.get("work_type") or kwargs.get("work_type"),
	}


def _reporting_status_text(row):
	if row.get("task_status"):
		return row.get("task_status")
	return "Submitted" if cint(row.get("docstatus")) == 1 else "Draft"


def _reporting_export_payload(filters=None, **kwargs):
	args = _parse_export_filters(filters, **kwargs)
	args["for_export"] = 1
	return get_reporting_dashboard_data(**args)


@frappe.whitelist()
def download_reporting_excel(filters=None, from_date=None, to_date=None, employee=None, section=None, status=None, work_type=None):
	from frappe.utils.xlsxutils import make_xlsx

	payload = _reporting_export_payload(
		filters,
		from_date=from_date,
		to_date=to_date,
		employee=employee,
		section=section,
		status=status,
		work_type=work_type,
	)
	args = _parse_export_filters(filters, from_date=from_date, to_date=to_date, employee=employee, section=section, status=status, work_type=work_type)
	kpis = payload.get("kpis") or {}
	missing = payload.get("missing_reports") or {}

	sheet = [
		[_("Reporting Report")],
		[_("From Date"), args.get("from_date") or ""],
		[_("To Date"), args.get("to_date") or ""],
		[_("Employee"), args.get("employee") or _("All")],
		[_("Section"), args.get("section") or _("All")],
		[_("Status"), args.get("status") or _("All")],
		[_("Work Type"), args.get("work_type") or _("All")],
		[],
		[_("Total Reports"), kpis.get("total_reports") or 0],
		[_("Active Employees"), kpis.get("active_employees") or 0],
		[_("Did not add reports"), (missing.get("employee_count") or 0)],
		[],
		[
			_("Report"),
			_("Employee"),
			_("Date"),
			_("Time"),
			_("Work Type"),
			_("Task / Activity"),
			_("Status"),
		],
	]
	for row in payload.get("rows") or []:
		sheet.append(
			[
				row.get("name") or "",
				row.get("reported_by") or "",
				str(row.get("posting_date") or ""),
				str(row.get("posting_time") or ""),
				row.get("work_type") or "",
				row.get("activity") or row.get("description") or "",
				_reporting_status_text(row),
			]
		)

	sheet.extend(
		[
			[],
			[_("Employees who did not add reports")],
			[_("Employee"), _("Employee ID"), _("Section"), _("Missing days"), _("Missing dates")],
		]
	)
	for emp in missing.get("employees") or []:
		sheet.append(
			[
				emp.get("employee_name") or "",
				emp.get("employee") or "",
				emp.get("department") or "",
				cint(emp.get("missing_days")),
				", ".join(emp.get("missing_dates") or []),
			]
		)

	xlsx_file = make_xlsx(sheet, "Reporting Report")
	frappe.response["filename"] = "reporting_report.xlsx"
	frappe.response["filecontent"] = xlsx_file.getvalue()
	frappe.response["type"] = "binary"


@frappe.whitelist()
def download_reporting_pdf(filters=None, from_date=None, to_date=None, employee=None, section=None, status=None, work_type=None):
	from frappe.utils.pdf import get_pdf

	payload = _reporting_export_payload(
		filters,
		from_date=from_date,
		to_date=to_date,
		employee=employee,
		section=section,
		status=status,
		work_type=work_type,
	)
	args = _parse_export_filters(
		filters,
		from_date=from_date,
		to_date=to_date,
		employee=employee,
		section=section,
		status=status,
		work_type=work_type,
	)
	html = _reporting_pdf_html(payload, args)
	try:
		filecontent = get_pdf(html)
	except Exception:
		frappe.log_error(frappe.get_traceback(), "Reporting Report PDF")
		frappe.throw(_("Could not generate PDF. Use Print and choose Save as PDF."))
	frappe.local.response.filename = "reporting_report.pdf"
	frappe.local.response.filecontent = filecontent
	frappe.local.response.type = "pdf"


def _esc(value):
	return frappe.utils.escape_html("" if value is None else str(value))


def _reporting_pdf_html(payload, args):
	kpis = payload.get("kpis") or {}
	missing = payload.get("missing_reports") or {}
	rows = payload.get("rows") or []
	row_html = []
	for row in rows:
		dt = f"{row.get('posting_date') or ''} {row.get('posting_time') or ''}".strip()
		row_html.append(
			"<tr>"
			f"<td>{_esc(row.get('name'))}</td>"
			f"<td>{_esc(row.get('reported_by'))}</td>"
			f"<td>{_esc(dt)}</td>"
			f"<td>{_esc(row.get('work_type'))}</td>"
			f"<td>{_esc(row.get('activity') or row.get('description'))}</td>"
			f"<td>{_esc(_reporting_status_text(row))}</td>"
			"</tr>"
		)
	if not row_html:
		row_html.append(f'<tr><td colspan="6">{_esc(_("No reports found for selected filters."))}</td></tr>')

	missing_html = []
	for emp in missing.get("employees") or []:
		missing_html.append(
			"<tr>"
			f"<td>{_esc(emp.get('employee_name'))}</td>"
			f"<td>{_esc(emp.get('employee'))}</td>"
			f"<td>{_esc(emp.get('department'))}</td>"
			f"<td>{cint(emp.get('missing_days'))}</td>"
			f"<td>{_esc(', '.join(emp.get('missing_dates') or []))}</td>"
			"</tr>"
		)
	if not missing_html:
		missing_html.append(
			f'<tr><td colspan="5">{_esc(_("Everyone submitted a report on working days in this range."))}</td></tr>'
		)

	return f"""
	<html>
	<head>
		<meta charset="utf-8">
		<style>
			body {{ font-family: DejaVu Sans, sans-serif; font-size: 11px; color: #111; }}
			h1 {{ font-size: 18px; margin: 0 0 8px; }}
			.meta {{ margin-bottom: 12px; color: #444; }}
			.kpis td {{ padding: 4px 10px 4px 0; }}
			table.data {{ width: 100%; border-collapse: collapse; margin-top: 8px; }}
			table.data th, table.data td {{ border: 1px solid #ccc; padding: 5px 6px; vertical-align: top; }}
			table.data th {{ background: #f3f4f6; text-align: left; }}
			h2 {{ font-size: 13px; margin: 16px 0 6px; }}
		</style>
	</head>
	<body>
		<h1>{_esc(_("Reporting Report"))}</h1>
		<div class="meta">
			{_esc(_("From Date"))}: <b>{_esc(args.get("from_date") or "-")}</b>
			&nbsp;|&nbsp; {_esc(_("To Date"))}: <b>{_esc(args.get("to_date") or "-")}</b>
			&nbsp;|&nbsp; {_esc(_("Employee"))}: <b>{_esc(args.get("employee") or _("All"))}</b>
			&nbsp;|&nbsp; {_esc(_("Section"))}: <b>{_esc(args.get("section") or _("All"))}</b>
		</div>
		<table class="kpis">
			<tr>
				<td>{_esc(_("Total Reports"))}: <b>{cint(kpis.get("total_reports"))}</b></td>
				<td>{_esc(_("Active Employees"))}: <b>{cint(kpis.get("active_employees"))}</b></td>
				<td>{_esc(_("Did not add reports"))}: <b>{cint(missing.get("employee_count"))}</b></td>
			</tr>
		</table>
		<h2>{_esc(_("Report Details"))}</h2>
		<table class="data">
			<thead>
				<tr>
					<th>{_esc(_("Report"))}</th>
					<th>{_esc(_("Employee"))}</th>
					<th>{_esc(_("Date/Time"))}</th>
					<th>{_esc(_("Work Type"))}</th>
					<th>{_esc(_("Task / Activity"))}</th>
					<th>{_esc(_("Status"))}</th>
				</tr>
			</thead>
			<tbody>{"".join(row_html)}</tbody>
		</table>
		<h2>{_esc(_("Employees who did not add reports"))}</h2>
		<table class="data">
			<thead>
				<tr>
					<th>{_esc(_("Employee"))}</th>
					<th>{_esc(_("Employee ID"))}</th>
					<th>{_esc(_("Section"))}</th>
					<th>{_esc(_("Missing days"))}</th>
					<th>{_esc(_("Missing dates"))}</th>
				</tr>
			</thead>
			<tbody>{"".join(missing_html)}</tbody>
		</table>
	</body>
	</html>
	"""

