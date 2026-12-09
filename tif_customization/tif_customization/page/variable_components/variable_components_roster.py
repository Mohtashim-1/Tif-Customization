"""Period roster + Employee Attendance helpers for Variable Components."""

import calendar

import frappe
from frappe import _
from frappe.utils import add_days, add_months, cint, flt, formatdate, getdate
from tif_customization.tif_customization.otr_activity_pay import is_otr_full_time, otr_employees, uses_otr_cycles

_PAYROLL_MONTHS = [
	"January",
	"February",
	"March",
	"April",
	"May",
	"June",
	"July",
	"August",
	"September",
	"October",
	"November",
	"December",
]


def month_year_from_period_end(end_date):
	end_date = getdate(end_date)
	return _PAYROLL_MONTHS[end_date.month - 1], end_date.year


def _roster_doctype_exists():
	return frappe.db.exists("DocType", "Variable Components Roster")


# ---------------------------------------------------------------------------
# Field Officer payroll cycle (21st → 20th)
# Field officers (OTR department / Field Officer records) are paid on a
# 21st–20th cycle; everyone else stays on the 26th–25th cycle.
# Main 26–25 periods ending on/after this date leave field officers out.
# ---------------------------------------------------------------------------
FIELD_OFFICER_DEPARTMENT_PREFIX = "Outreach Training"
MAIN_CYCLE_EXCLUDES_FIELD_OFFICERS_FROM = getdate("2026-11-25")

# OTR / Field Officer staff who stay on the regular 26th → 25th cycle
# (HR instruction, Nov 2026). They are never moved to the 21–20 sheet.
FIELD_OFFICERS_ON_MAIN_CYCLE = frozenset(
	{
		"HR-EMP-00010",  # Azeem Baig
		"HR-EMP-00026",  # Naeem Saeed
		"HR-EMP-00025",  # Abdul Raheem
		"HR-EMP-00036",  # M. Adnan Munir
		"HR-EMP-00162",  # Fida Hussain
		"HR-EMP-00039",  # Muhammad Zubair
		"HR-EMP-00013",  # Muhammad Zahid
		"HR-EMP-00159",  # Muhammad Waqas Khan
		"HR-EMP-00022",  # Muhammad Ajmal
		"HR-EMP-00187",  # Sami Ullah
		"HR-EMP-00033",  # Abdul Kabeer
		"HR-EMP-00188",  # Shafiq ur Rehman
		"HR-EMP-00255",  # Nazim Uddin
	}
)


def is_field_officer_period(start_date, end_date):
	if not (start_date and end_date):
		return False
	start, end = getdate(start_date), getdate(end_date)
	return (start, end) in (
		legacy_field_officer_cycle_dates(end.year, end.month),
		field_officer_cycle_dates(end.year, end.month),
	)


def legacy_field_officer_cycle_dates(year, month):
	"""Field officer payroll month (by end date): Nov 2026 => 21 Oct 2026 – 20 Nov 2026."""
	year, month = int(year), int(month)
	end = getdate(f"{year}-{month:02d}-20")
	prev = add_months(getdate(f"{year}-{month:02d}-01"), -1)
	start = getdate(f"{prev.year}-{prev.month:02d}-21")
	return start, end


def field_officer_cycle_dates(year, month):
	year, month = int(year), int(month)
	prev = add_months(getdate(f"{year}-{month:02d}-01"), -1)
	return getdate(f"{prev.year}-{prev.month:02d}-23"), getdate(f"{year}-{month:02d}-22")


def field_officer_employee_ids(company=None):
	"""Active OTR department staff plus anyone linked on an active Field Officer record."""
	filters = {"status": "Active", "department": ["like", f"{FIELD_OFFICER_DEPARTMENT_PREFIX}%"]}
	if company:
		filters["company"] = company
	ids = set(frappe.get_all("Employee", filters=filters, pluck="name"))
	if frappe.db.exists("DocType", "Field Officer"):
		linked = frappe.get_all(
			"Field Officer",
			filters={"status": "Active", "employee": ["is", "set"]},
			pluck="employee",
		)
		if linked:
			emp_filters = {"name": ["in", linked], "status": "Active"}
			if company:
				emp_filters["company"] = company
			ids.update(frappe.get_all("Employee", filters=emp_filters, pluck="name"))
	return ids - FIELD_OFFICERS_ON_MAIN_CYCLE


def period_segment(start_date, end_date):
	"""Both historical and current Field Officer cycle dates share the field menu."""
	return "field_officer" if is_field_officer_period(start_date, end_date) else "main"


def _roster_scope(company, start_date, end_date):
	"""
	Which employees belong on this period's roster.
	Returns (keep_only, leave_out): sets of employee ids, or None.
	"""
	start, end = getdate(start_date), getdate(end_date)
	if uses_otr_cycles(company, end):
		otr = otr_employees(company)
		otr_ids = {employee.name for employee in otr}
		part_time = {employee.name for employee in otr if not is_otr_full_time(employee.employment_type)}
		legacy = field_officer_employee_ids(company) - otr_ids
		if (start, end) == field_officer_cycle_dates(end.year, end.month):
			return part_time, None
		if (start, end) == legacy_field_officer_cycle_dates(end.year, end.month):
			return legacy, None
		if (start, end) == tif_26th_cycle_dates(end.year, end.month):
			return None, part_time | legacy
		return None, otr_ids | legacy
	if is_field_officer_period(start, end):
		return field_officer_employee_ids(company), None
	if getdate(end_date) >= MAIN_CYCLE_EXCLUDES_FIELD_OFFICERS_FROM:
		return None, field_officer_employee_ids(company)
	return None, None


def scoped_payroll_ids(company, start_date, end_date, employee_ids):
	if not uses_otr_cycles(company, end_date):
		return list(employee_ids)
	keep_only, leave_out = _roster_scope(company, start_date, end_date)
	return [
		employee for employee in employee_ids
		if (keep_only is None or employee in keep_only) and employee not in (leave_out or ())
	]


def get_active_employees(company, start_date, end_date):
	"""Active employees for company valid during payroll period."""
	start_date, end_date = getdate(start_date), getdate(end_date)
	filters = {"status": "Active"}
	if company:
		filters["company"] = company

	employees = frappe.get_all(
		"Employee",
		filters=filters,
		fields=[
			"name",
			"employee_name",
			"designation",
			"department",
			"branch",
			"employment_type",
			"company",
			"bank_name",
			"bank_ac_no",
			"date_of_joining",
			"relieving_date",
		],
		order_by="employee_name asc",
	)
	out = []
	for emp in employees:
		joining = emp.get("date_of_joining")
		relieving = emp.get("relieving_date")
		if joining and getdate(joining) > end_date:
			continue
		if relieving and getdate(relieving) < start_date:
			continue
		out.append(emp)
	return out


def employee_payroll_block_reason(emp, payroll_date):
	"""
	Why payroll / Additional Salary cannot be created for this employee in this period.

	Uses period dates (joining / relieving), not today's roster status alone.
	Someone who Left in October must still be editable for a July cycle.
	HRMS only hard-blocks status == "Inactive" (not "Left").
	"""
	if not emp:
		return _("Employee not found")

	if isinstance(emp, str):
		row = frappe.db.get_value(
			"Employee",
			emp,
			["name", "employee_name", "status", "date_of_joining", "relieving_date"],
			as_dict=True,
		)
	else:
		row = emp
		# Name-index matches may omit dates — refresh when needed
		if row and (row.get("relieving_date") is None and row.get("date_of_joining") is None):
			full = frappe.db.get_value(
				"Employee",
				row.get("name") or emp,
				["name", "employee_name", "status", "date_of_joining", "relieving_date"],
				as_dict=True,
			)
			if full:
				row = full

	if not row:
		return _("Employee not found")

	emp_id = row.get("name") or emp
	status = (row.get("status") or "").strip()
	payroll_date = getdate(payroll_date)
	joining = row.get("date_of_joining")
	relieving = row.get("relieving_date")

	if joining and payroll_date < getdate(joining):
		return _("Payroll date can not be less than employee's joining date ({0})").format(
			formatdate(joining)
		)

	# Match HRMS Additional Salary: block only when payroll_date > relieving_date
	if relieving and payroll_date > getdate(relieving):
		return _("Payroll date can not be greater than employee's relieving date ({0})").format(
			formatdate(relieving)
		)

	# validate_active_employee() only rejects status "Inactive" (Left is OK if dates pass)
	if status == "Inactive":
		return _("Transactions cannot be created for an Inactive Employee ({0})").format(emp_id)

	return None


def roster_count(company, start_date, end_date):
	if not _roster_doctype_exists():
		return 0
	return frappe.db.count(
		"Variable Components Roster",
		{"company": company, "start_date": start_date, "end_date": end_date},
	)


def initialize_period_roster(company, start_date, end_date, force=0):
	"""Create roster rows for all active employees (first-time setup for period)."""
	if not _roster_doctype_exists():
		frappe.throw(_("Variable Components Roster DocType is not installed. Run bench migrate."))

	start_date, end_date = getdate(start_date), getdate(end_date)
	company = company or frappe.defaults.get_global_default("company")

	if roster_count(company, start_date, end_date) and not cint(force):
		included = len(get_included_employee_ids(company, start_date, end_date))
		return {
			"initialized": False,
			"employee_count": included,
			"message": _("Period roster already exists ({0} employees on sheet). Use Reload to refresh.").format(
				included
			),
		}

	active = get_active_employees(company, start_date, end_date)
	keep_only, leave_out = _roster_scope(company, start_date, end_date)
	if keep_only is not None:
		active = [e for e in active if e.name in keep_only]
		# Anyone no longer on the 21–20 cycle (e.g. moved back to 26–25) leaves this sheet.
		for name in frappe.get_all(
			"Variable Components Roster",
			filters={
				"company": company,
				"start_date": start_date,
				"end_date": end_date,
				"employee": ["not in", list(keep_only) or [""]],
				"excluded": 0,
				"manually_added": 0,
			},
			pluck="name",
		):
			frappe.db.set_value("Variable Components Roster", name, "excluded", 1)
	if leave_out:
		active = [e for e in active if e.name not in leave_out]
		# Field officers on a main sheet (not added by hand) move to the 21–20 cycle.
		for name in frappe.get_all(
			"Variable Components Roster",
			filters={
				"company": company,
				"start_date": start_date,
				"end_date": end_date,
				"employee": ["in", list(leave_out)],
				"excluded": 0,
				"manually_added": 0,
			},
			pluck="name",
		):
			frappe.db.set_value("Variable Components Roster", name, "excluded", 1)
	created = updated = 0
	for emp in active:
		filters = {
			"company": company,
			"start_date": start_date,
			"end_date": end_date,
			"employee": emp.name,
		}
		name = frappe.db.get_value("Variable Components Roster", filters)
		if name:
			doc = frappe.get_doc("Variable Components Roster", name)
			if doc.excluded and not doc.manually_added:
				doc.excluded = 0
				doc.save(ignore_permissions=True)
				updated += 1
		else:
			doc = frappe.new_doc("Variable Components Roster")
			doc.update(filters)
			doc.employee_name = emp.employee_name
			doc.excluded = 0
			doc.manually_added = 0
			doc.insert(ignore_permissions=True)
			created += 1

	return {
		"initialized": True,
		"created": created,
		"updated": updated,
		"employee_count": len(get_included_employee_ids(company, start_date, end_date)),
		"message": _("Loaded {0} active employees for this period.").format(created + updated),
	}


def get_included_employee_ids(company, start_date, end_date):
	if not _roster_doctype_exists():
		return [e.name for e in get_active_employees(company, start_date, end_date)]

	rows = frappe.get_all(
		"Variable Components Roster",
		filters={
			"company": company,
			"start_date": start_date,
			"end_date": end_date,
			"excluded": 0,
		},
		pluck="employee",
	)
	return scoped_payroll_ids(company, start_date, end_date, rows or [])


def get_excluded_employee_ids(company, start_date, end_date):
	"""Employees explicitly removed from this period sheet."""
	if not _roster_doctype_exists():
		return []

	rows = frappe.get_all(
		"Variable Components Roster",
		filters={
			"company": company,
			"start_date": start_date,
			"end_date": end_date,
			"excluded": 1,
		},
		pluck="employee",
	)
	return list(rows or [])


def ensure_period_roster(company, start_date, end_date):
	"""Auto-create roster on first open of a period."""
	if not _roster_doctype_exists():
		return {"auto_initialized": False}
	if roster_count(company, start_date, end_date):
		return {"auto_initialized": False}
	result = initialize_period_roster(company, start_date, end_date, force=0)
	result["auto_initialized"] = True
	return result


def set_roster_excluded(company, start_date, end_date, employees, excluded=1):
	employees = list({e for e in (employees or []) if e})
	if not employees:
		return {"updated": 0}

	start_date, end_date = getdate(start_date), getdate(end_date)
	updated = 0
	for employee in employees:
		filters = {
			"company": company,
			"start_date": start_date,
			"end_date": end_date,
			"employee": employee,
		}
		name = frappe.db.get_value("Variable Components Roster", filters)
		if name:
			frappe.db.set_value(
				"Variable Components Roster",
				name,
				{"excluded": cint(excluded), "manually_added": 0 if excluded else 1},
				update_modified=True,
			)
		else:
			doc = frappe.new_doc("Variable Components Roster")
			doc.update(filters)
			doc.employee_name = frappe.db.get_value("Employee", employee, "employee_name")
			doc.excluded = cint(excluded)
			doc.manually_added = 0 if excluded else 1
			doc.insert(ignore_permissions=True)
		updated += 1

	return {"updated": updated}


def _payable_days_from_attendance(doc, month_days, deduction_days, unsynced_leave_days=0):
	"""
	Match Monthly Attendance Summary:
	- as per need → present check-in days − (late/half after leave credit)
	- otherwise → month_days − deduction_days
	"""
	try:
		from hr_vfg.hr_ventureforce_global.report.monthly_attendance_summary.monthly_attendance_summary import (
			_is_as_per_need,
			_present_days_excluding_holidays,
			_present_on_holiday_days,
		)

		if _is_as_per_need(doc.employment_type):
			present_base = flt(_present_days_excluding_holidays(doc)) + flt(
				_present_on_holiday_days(doc)
			)
			half_lates = flt(doc.lates_for_absent) + _uncovered_half_day_deduction(doc)
			as_need_deduction = max(0.0, half_lates - flt(unsynced_leave_days))
			return max(0.0, present_base - as_need_deduction)
	except Exception:
		pass
	return max(0.0, flt(month_days) - flt(deduction_days))


def _uncovered_half_day_deduction(doc):
	"""0.5 per half-day not covered by an approved half-day leave on that date."""
	try:
		from hr_vfg.hr_ventureforce_global.report.monthly_attendance_summary.monthly_attendance_summary import (
			_uncovered_half_day_deduction as _ded,
		)

		return _ded(doc)
	except Exception:
		# Same rule as monthly_attendance_summary when that module is unavailable
		deduction = 0.0
		for row in doc.table1 or []:
			if not row.half_day:
				continue
			row_date = getdate(row.date)
			covered = frappe.db.exists(
				"Leave Application",
				{
					"employee": doc.employee,
					"from_date": ("<=", row_date),
					"to_date": (">=", row_date),
					"status": "Approved",
					"docstatus": 1,
					"half_day": 1,
					"half_day_date": row_date,
				},
			)
			if covered:
				continue
			deduction += 0.5
		return deduction


def _approved_leave_by_employee(employee_names, end_date):
	"""Approved leave applications overlapping the payroll period, grouped by employee."""
	if not employee_names:
		return {}

	end = getdate(end_date)
	apps = frappe.get_all(
		"Leave Application",
		filters={
			"employee": ("in", list(employee_names)),
			"status": "Approved",
			"docstatus": 1,
			"from_date": ("<=", end),
			"to_date": (">=", add_days(end, -60)),
		},
		fields=["employee", "from_date", "to_date", "half_day", "half_day_date"],
	)
	out = {}
	for app in apps:
		out.setdefault(app.employee, []).append(app)
	return out


def _leave_on_date(leave_apps, row_date):
	"""Approved leave covering row_date, preferring a half-day match on that exact date."""
	match = None
	for app in leave_apps:
		if not (getdate(app.from_date) <= row_date <= getdate(app.to_date)):
			continue
		is_half = bool(cint(app.half_day)) and app.half_day_date and getdate(app.half_day_date) == row_date
		if is_half:
			return {"half_day_on_date": True}
		match = {"half_day_on_date": False}
	return match


def _unsynced_leave_credit(doc, leave_apps):
	"""Days wrongly charged for approved leave the attendance sheet has not picked up.

	Employee Attendance clears absent / half-day flags for approved leave on save, so a
	sheet last saved before the leave was approved keeps charging those days as absent.
	"""
	if not leave_apps:
		return 0.0

	credit = 0.0
	for row in doc.table1 or []:
		if cint(getattr(row, "mark_leave", 0)):
			continue
		if not (cint(row.absent) or cint(row.half_day)):
			continue
		leave = _leave_on_date(leave_apps, getdate(row.date))
		if not leave:
			continue
		if cint(row.half_day):
			# a genuine half-day leave is already excluded from the half-day deduction
			if not leave["half_day_on_date"]:
				credit += 0.5
		else:
			credit += 1.0
	return credit


def attendance_by_employee(employees, end_date):
	"""Payable days and deductions from Employee Attendance (hr_vfg)."""
	if not frappe.db.exists("DocType", "Employee Attendance"):
		return {}

	month_str, year = month_year_from_period_end(end_date)
	employee_names = [emp.name if hasattr(emp, "name") else emp for emp in employees]
	leave_map = _approved_leave_by_employee(employee_names, end_date)

	out = {}
	for emp_name in employee_names:
		ea_name = frappe.db.get_value(
			"Employee Attendance",
			{"employee": emp_name, "month": month_str, "year": year},
			"name",
		)
		if not ea_name:
			out[emp_name] = {
				"has_attendance": 0,
				"employee_attendance": "",
				"month_days": 0,
				"payable_days": 0,
				"present_days": 0,
				"deduction_days": 0,
				"total_absents": 0,
				"leave_days": 0,
				"unsynced_leave_days": 0,
				"attendance_month": month_str,
				"attendance_year": year,
			}
			continue

		doc = frappe.get_doc("Employee Attendance", ea_name)
		# Align with Monthly Attendance Summary: only adjust mid-cycle join/exit
		try:
			from hr_vfg.hr_ventureforce_global.report.monthly_attendance_summary.monthly_attendance_summary import (
				_count_flag_in_period,
				_eligible_days_in_period,
				_employment_bounds,
				_is_mid_cycle_join_or_exit,
				_lates_for_absent_in_period,
				_uncovered_half_day_deduction as _mas_half,
			)

			bounds = _employment_bounds(emp_name)
			doj = bounds.get("date_of_joining")
			relieving = bounds.get("relieving_date")
			if _is_mid_cycle_join_or_exit(doc, doj, relieving):
				eligible = _eligible_days_in_period(doc, doj, relieving)
				month_days = flt(eligible) if eligible > 0 else flt(doc.month_days)
				half_day_deduction = _mas_half(doc, doj, relieving)
				absents = _count_flag_in_period(doc, "absent", doj, relieving)
				lates_for_absent = _lates_for_absent_in_period(doc, doj, relieving)
			else:
				month_days = flt(doc.month_days)
				half_day_deduction = _mas_half(doc)
				absents = flt(doc.total_absents)
				lates_for_absent = flt(doc.lates_for_absent)
		except Exception:
			half_day_deduction = _uncovered_half_day_deduction(doc)
			absents = flt(doc.total_absents)
			lates_for_absent = flt(doc.lates_for_absent)
			month_days = flt(doc.month_days)

		charged_days = flt(absents) + half_day_deduction + flt(lates_for_absent)
		unsynced_leave_days = _unsynced_leave_credit(doc, leave_map.get(emp_name) or [])
		deduction_days = max(0.0, charged_days - unsynced_leave_days)
		# Same payable rule as Monthly Attendance Summary (as-per-need = days worked)
		payable_days = _payable_days_from_attendance(doc, month_days, deduction_days, unsynced_leave_days)

		out[emp_name] = {
			"has_attendance": 1,
			"employee_attendance": ea_name,
			"month_days": month_days,
			"payable_days": payable_days,
			"present_days": flt(doc.present_days),
			"deduction_days": deduction_days,
			"total_absents": flt(absents),
			"half_day_deduction": half_day_deduction,
			"lates_for_absent": flt(lates_for_absent),
			"leave_days": flt(doc.total_leaves) + unsynced_leave_days,
			"unsynced_leave_days": unsynced_leave_days,
			"total_working_days": flt(doc.total_working_days) or month_days,
			"attendance_month": month_str,
			"attendance_year": year,
		}
		out[emp_name]["fuel_daily_off_days"] = _fuel_off_days_from_rows(doc, emp_name)
		# Used by the portal to recompute Fuel Deduction live when Fuel is edited.
		out[emp_name]["fuel_off_days"] = _fuel_absent_days(out[emp_name])
		out[emp_name]["fuel_base_days"] = _fuel_deduction_base_days(out[emp_name])
	return out


FUEL_BASE_DAYS = 30


def _fuel_deduction_base_days(attendance=None):
	"""
	Per-day fuel rate is always fuel / 30, whatever the month length (28/30/31).
	e.g. fuel 15,000, 2 days leave → 15,000 / 30 × 2 = 1,000 deducted (28 days paid).
	"""
	return FUEL_BASE_DAYS


def _fuel_off_days_from_rows(doc, emp_name):
	"""
	Fuel off-days counted day by day from the attendance rows.

	A day the employee was absent / on leave and never checked in counts as a
	FULL day — including Saturday, even though Saturday is a half working day
	(a Saturday leave is a 0.5 leave application, but no fuel was used at all).
	A day they checked in but took a half-day leave counts 0.5.
	A day they checked in without leave (late / early / missing checkout flagged
	as half day) counts 0 — they came, so fuel was used.
	Weekly offs, public holidays and days outside employment are skipped.
	Returns None when the attendance has no daily rows.
	"""
	rows = doc.get("table1") or []
	if not rows:
		return None
	doj, relieving = frappe.db.get_value(
		"Employee", emp_name, ["date_of_joining", "relieving_date"]
	) or (None, None)
	days = 0.0
	for r in rows:
		if cint(r.get("weekly_off")) or cint(r.get("public_holiday")):
			continue
		day = getdate(r.get("date")) if r.get("date") else None
		if day and ((doj and day < getdate(doj)) or (relieving and day > getdate(relieving))):
			continue
		missed = (
			cint(r.get("absent"))
			or cint(r.get("mark_absent"))
			or cint(r.get("mark_leave"))
			or cint(r.get("half_day"))
			or cint(r.get("mark_half_day"))
		)
		if not missed:
			continue
		came_in = bool(str(r.get("check_in_1") or "").strip() or str(r.get("check_out_1") or "").strip())
		if not came_in:
			days += 1.0
		elif cint(r.get("mark_leave")):
			days += 0.5
	return days


def _fuel_absent_days(attendance):
	"""
	Days that should reduce fuel allowance: every day the employee did not come
	to work, whether absent or on leave (fuel is not paid for those days).

	Preferred: day-by-day count from attendance rows (_fuel_off_days_from_rows),
	so a missed Saturday counts as a full day.
	Fallback = absents + uncovered half days + leave days (full / half, paid or unpaid).
	Unlike the salary deduction, approved leave is NOT credited back here.
	Approved leave that attendance still marks absent (unsynced) is already in
	the absents count, so it is not added twice. Lates-for-absent are excluded
	because the employee did come in.
	If nothing is flagged but present < working days, use the gap.
	"""
	working = flt(attendance.get("total_working_days"))
	daily = attendance.get("fuel_daily_off_days")
	if daily is not None:
		days = flt(daily)
		return min(days, working) if working > 0 else days

	absents = flt(attendance.get("total_absents"))
	half_days = flt(attendance.get("half_day_deduction"))
	leave_days = max(
		0.0, flt(attendance.get("leave_days")) - flt(attendance.get("unsynced_leave_days"))
	)
	days = absents + half_days + leave_days

	working = flt(attendance.get("total_working_days"))
	if days <= 0:
		present = flt(attendance.get("present_days"))
		if working > 0 and present >= 0 and working > present:
			days = working - present
	if working > 0:
		days = min(days, working)
	return days


def compute_fuel_deduction(fuel_amount, attendance):
	"""
	Fuel deduction = (fuel allowance / 30) × days absent or on leave.

	Always 30 days, even in a 31-day month: fuel 15,000, 2 days absent/leave
	→ 15,000 / 30 × 2 = 1,000 deducted, employee paid for 28 days.
	Days come from attendance (or working−present when nothing is flagged).
	"""
	fuel_amount = flt(fuel_amount)
	if fuel_amount <= 0 or not attendance or not attendance.get("has_attendance"):
		return 0.0
	base_days = _fuel_deduction_base_days(attendance)
	absent_days = min(_fuel_absent_days(attendance), base_days)
	if base_days <= 0 or absent_days <= 0:
		return 0.0
	return round(fuel_amount / base_days * absent_days, 2)


def apply_attendance_to_amounts(amounts, assigned_gross, attendance, earning_keys):
	"""
	Pro-rate leave / fuel deductions from attendance.

	Only fills empty values — if HR already entered (or saved) leave_ded / fuel_ded,
	those manual adjustments are kept.
	"""
	if not attendance or not attendance.get("has_attendance"):
		return amounts

	month_days = flt(attendance.get("month_days"))
	deduction_days = flt(attendance.get("deduction_days"))

	# Leave / absents deduction from gross (only when not already entered)
	if month_days > 0 and deduction_days > 0 and flt(amounts.get("leave_ded")) <= 0:
		per_day = flt(assigned_gross) / month_days if assigned_gross else 0
		if per_day > 0:
			amounts["leave_ded"] = per_day * deduction_days

	# Fuel deduction suggestion from absents — do not overwrite HR adjustments
	fuel = flt(amounts.get("fuel"))
	if fuel > 0 and flt(amounts.get("fuel_ded")) <= 0:
		amounts["fuel_ded"] = compute_fuel_deduction(fuel, attendance)

	return amounts


def tif_26th_cycle_dates(year, month):
	"""
	TIF payroll month (by end date): June 2026 => 26 May 2026 – 25 Jun 2026.
	"""
	year, month = int(year), int(month)
	end = getdate(f"{year}-{month:02d}-25")
	prev = add_months(getdate(f"{year}-{month:02d}-01"), -1)
	start = getdate(f"{prev.year}-{prev.month:02d}-26")
	return start, end


def period_starting_on_26th(year, month):
	"""Period that starts 26th of given month: 26 Jun 2026 – 25 Jul 2026."""
	year, month = int(year), int(month)
	start = getdate(f"{year}-{month:02d}-26")
	nxt = add_months(start, 1)
	end = getdate(f"{nxt.year}-{nxt.month:02d}-25")
	return start, end


def custom_period_options(company=None):
	if not frappe.db.exists("DocType", "Variable Components Period"):
		return []
	filters = {}
	if company:
		filters["company"] = company
	rows = frappe.get_all(
		"Variable Components Period",
		filters=filters,
		fields=[
			"company",
			"period_label",
			"start_date",
			"end_date",
			"payroll_month",
			"payroll_year",
		],
		order_by="end_date desc",
		limit=48,
	)
	options = []
	for r in rows:
		end = getdate(r.end_date)
		options.append(
			{
				"label": r.period_label
				or f"{formatdate(r.start_date)} – {formatdate(r.end_date)}",
				"month": r.payroll_month or end.month,
				"year": r.payroll_year or end.year,
				"start_date": str(r.start_date),
				"end_date": str(r.end_date),
				"company": r.company,
				"is_custom_period": 1,
			}
		)
	return options


def get_period_status(company, start_date, end_date):
	"""Draft / approval / finalized state for the active payroll period."""
	empty = {
		"status": "Draft",
		"draft_saved_on": None,
		"finalized_on": None,
		"submitted_by": None,
		"submitted_for_approval_on": None,
		"approved_by": None,
		"approved_on": None,
		"rejection_reason": None,
		"approval_remarks": None,
	}
	if not frappe.db.exists("DocType", "Variable Components Period"):
		return empty

	filters = {
		"company": company,
		"start_date": getdate(start_date),
		"end_date": getdate(end_date),
	}
	fields = [
		"name",
		"status",
		"draft_saved_on",
		"finalized_on",
		"period_label",
		"submitted_by",
		"submitted_for_approval_on",
		"approved_by",
		"approved_on",
		"rejection_reason",
		"approval_remarks",
	]
	try:
		row = frappe.db.get_value(
			"Variable Components Period",
			filters,
			fields,
			as_dict=True,
		)
	except Exception:
		row = frappe.db.get_value(
			"Variable Components Period",
			filters,
			["name", "status", "draft_saved_on", "finalized_on", "period_label"],
			as_dict=True,
		)
	if not row:
		return empty
	out = dict(empty)
	out.update({k: row.get(k) for k in fields if k in row})
	out["status"] = row.get("status") or "Draft"
	return out


def _get_or_create_period_doc(company, start_date, end_date):
	start_date, end_date = getdate(start_date), getdate(end_date)
	company = company or frappe.defaults.get_global_default("company")
	name = frappe.db.get_value(
		"Variable Components Period",
		{"company": company, "start_date": start_date, "end_date": end_date},
	)
	if name:
		return frappe.get_doc("Variable Components Period", name)
	doc = frappe.new_doc("Variable Components Period")
	doc.company = company
	doc.start_date = start_date
	doc.end_date = end_date
	doc.status = "Draft"
	doc.insert(ignore_permissions=True)
	return doc


EDITABLE_PERIOD_STATUSES = frozenset({"Draft", "Rejected"})
LOCKED_BEFORE_FINALIZE = frozenset({"Pending COO Approval", "Approved", "Finalized"})


def mark_period_draft_saved(company, start_date, end_date):
	doc = _get_or_create_period_doc(company, start_date, end_date)
	if doc.status == "Finalized":
		frappe.throw(_("This period is already finalized. Cannot save draft."))
	if doc.status == "Pending COO Approval":
		frappe.throw(_("This period is pending COO approval. Withdraw it before editing."))
	if doc.status == "Approved":
		frappe.throw(_("This period is already approved by COO. Finalize payroll or ask COO to reject for edits."))
	doc.status = "Draft"
	doc.draft_saved_on = frappe.utils.now_datetime()
	doc.rejection_reason = None
	doc.save(ignore_permissions=True)
	return get_period_status(company, start_date, end_date)


def mark_period_submitted_for_approval(company, start_date, end_date, user=None):
	doc = _get_or_create_period_doc(company, start_date, end_date)
	if doc.status == "Finalized":
		frappe.throw(_("This period is already finalized."))
	if doc.status == "Pending COO Approval":
		frappe.throw(_("This period is already pending COO approval."))
	if doc.status == "Approved":
		frappe.throw(_("This period is already approved. Proceed to Finalize."))
	if doc.status not in EDITABLE_PERIOD_STATUSES:
		frappe.throw(_("Only Draft or Rejected periods can be submitted for COO approval."))

	user = user or frappe.session.user
	now = frappe.utils.now_datetime()
	doc.status = "Pending COO Approval"
	doc.submitted_by = user
	doc.submitted_for_approval_on = now
	doc.approved_by = None
	doc.approved_on = None
	doc.rejection_reason = None
	doc.approval_remarks = None
	if not doc.draft_saved_on:
		doc.draft_saved_on = now
	doc.save(ignore_permissions=True)
	return get_period_status(company, start_date, end_date)


def mark_period_approved(company, start_date, end_date, user=None, remarks=None):
	doc = _get_or_create_period_doc(company, start_date, end_date)
	if doc.status != "Pending COO Approval":
		frappe.throw(_("Only periods pending COO approval can be approved."))
	user = user or frappe.session.user
	doc.status = "Approved"
	doc.approved_by = user
	doc.approved_on = frappe.utils.now_datetime()
	doc.rejection_reason = None
	doc.approval_remarks = (remarks or "").strip() or None
	doc.save(ignore_permissions=True)
	return get_period_status(company, start_date, end_date)


def mark_period_rejected(company, start_date, end_date, reason, user=None):
	doc = _get_or_create_period_doc(company, start_date, end_date)
	if doc.status != "Pending COO Approval":
		frappe.throw(_("Only periods pending COO approval can be rejected."))
	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("Rejection reason is required."))
	user = user or frappe.session.user
	doc.status = "Rejected"
	doc.approved_by = user
	doc.approved_on = frappe.utils.now_datetime()
	doc.rejection_reason = reason
	doc.approval_remarks = None
	doc.save(ignore_permissions=True)
	return get_period_status(company, start_date, end_date)


def mark_period_withdrawn(company, start_date, end_date):
	"""HR withdraws a pending submission back to Draft."""
	doc = _get_or_create_period_doc(company, start_date, end_date)
	if doc.status != "Pending COO Approval":
		frappe.throw(_("Only pending COO approval periods can be withdrawn."))
	doc.status = "Draft"
	doc.approved_by = None
	doc.approved_on = None
	doc.rejection_reason = None
	doc.approval_remarks = None
	doc.save(ignore_permissions=True)
	return get_period_status(company, start_date, end_date)


def mark_period_finalized(company, start_date, end_date):
	doc = _get_or_create_period_doc(company, start_date, end_date)
	if doc.status != "Approved":
		frappe.throw(_("COO must approve this period before finalizing payroll."))
	doc.status = "Finalized"
	doc.finalized_on = frappe.utils.now_datetime()
	if not doc.draft_saved_on:
		doc.draft_saved_on = doc.finalized_on
	doc.save(ignore_permissions=True)
	return get_period_status(company, start_date, end_date)


def create_custom_period(company, start_date, end_date):
	"""Save a payroll period for Variable Components dropdown."""
	if not frappe.db.exists("DocType", "Variable Components Period"):
		frappe.throw(_("Run bench migrate to install Variable Components Period."))

	company = company or frappe.defaults.get_global_default("company")
	start_date, end_date = getdate(start_date), getdate(end_date)
	if end_date < start_date:
		frappe.throw(_("End Date cannot be before Start Date."))

	existing = frappe.db.get_value(
		"Variable Components Period",
		{"company": company, "start_date": start_date, "end_date": end_date},
		"name",
	)
	if existing:
		doc = frappe.get_doc("Variable Components Period", existing)
	else:
		doc = frappe.new_doc("Variable Components Period")
		doc.company = company
		doc.start_date = start_date
		doc.end_date = end_date
		doc.status = "Draft"
		doc.insert(ignore_permissions=True)
		doc.reload()

	end = getdate(end_date)
	prefix = "Field Officers · " if is_field_officer_period(start_date, end_date) else ""
	label = doc.period_label or f"{prefix}{calendar.month_name[end.month]} {end.year} ({formatdate(start_date)} – {formatdate(end_date)})"
	return {
		"name": doc.name,
		"label": label,
		"month": end.month,
		"year": end.year,
		"start_date": str(start_date),
		"end_date": str(end_date),
		"company": company,
		"message": _("Payroll period created: {0}").format(label),
	}


def extended_period_options(company=None):
	"""Period dropdown: custom periods + salary slips + attendance + calendar months."""
	from tif_customization.tif_customization.page.salary_register.salary_register import get_period_options

	seen = set()
	options = []

	def _add(opt):
		key = (str(opt.get("start_date")), str(opt.get("end_date")))
		if key in seen:
			return
		seen.add(key)
		options.append(opt)

	for opt in custom_period_options(company):
		_add(opt)

	for opt in get_period_options() or []:
		_add(opt)

	if frappe.db.exists("DocType", "Employee Attendance"):
		rows = frappe.db.sql(
			"""
			SELECT DISTINCT year, month
			FROM `tabEmployee Attendance`
			WHERE docstatus < 2
			ORDER BY year DESC, FIELD(month,
				'January','February','March','April','May','June',
				'July','August','September','October','November','December') DESC
			LIMIT 18
			""",
			as_dict=True,
		)
		for r in rows or []:
			try:
				month_idx = _PAYROLL_MONTHS.index(r.month) + 1
			except ValueError:
				continue
			year = int(r.year)
			last_day = calendar.monthrange(year, month_idx)[1]
			start = getdate(f"{year}-{month_idx:02d}-01")
			end = getdate(f"{year}-{month_idx:02d}-{last_day}")
			_add(
				{
					"label": f"{r.month} {year} ({frappe.utils.formatdate(start)} – {frappe.utils.formatdate(end)})",
					"month": month_idx,
					"year": year,
					"start_date": str(start),
					"end_date": str(end),
				}
			)

	today = getdate()
	for i in range(12):
		d = frappe.utils.add_months(today, -i)
		year, month = d.year, d.month
		last_day = calendar.monthrange(year, month)[1]
		start = getdate(f"{year}-{month:02d}-01")
		end = getdate(f"{year}-{month:02d}-{last_day}")
		_add(
			{
				"label": f"{calendar.month_name[month]} {year}",
				"month": month,
				"year": year,
				"start_date": str(start),
				"end_date": str(end),
			}
		)

	return options[:36]
