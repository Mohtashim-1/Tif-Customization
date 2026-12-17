from bisect import bisect_right
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
import json

import frappe
from frappe import _
from frappe.query_builder.functions import Coalesce
from frappe.utils import getdate, today

from tif_customization.tif_customization.doctype.field_visit.field_visit import FieldVisit


DATE_FIELDS = ("visit_date", "me_visit_date", "me_starting_date", "training_date", "mt_meeting_date", "ot_date")
TIMESTAMP_FIELDS = ("timestamp", "me_timestamp", "training_timestamp", "mt_timestamp")
OTR_DEPARTMENT_PREFIX = "Outreach Training"
OTR_COMPANY = "The ILM Foundation"
OTR_CUTOVER = getdate("2026-11-01")
OTR_PAY_COMPONENT = "OTR Activity Pay"
ATTENDANCE_DEDUCTIONS = {
	"Absents Deduction", "Halfday Deduction", "Late Absents", "Fuel Deducted", "Conveyance Allowance Deduction",
}
PROJECT_EMPLOYMENT_TYPES = {"contract base - as per need", "project base"}


def uses_otr_cycles(company, end_date):
	return bool(company == OTR_COMPANY and end_date and getdate(end_date) >= OTR_CUTOVER)


def additional_salary_start(company, start_date, end_date):
	"""Keep October's 26–25 payroll adjustments out of the transition cycle."""
	if company == OTR_COMPANY and (getdate(start_date), getdate(end_date)) == (
		date(2026, 10, 23), date(2026, 11, 22)
	):
		return date(2026, 10, 26)
	return start_date


def otr_employees(company):
	return frappe.get_all(
		"Employee",
		filters={"company": company, "department": ["like", f"{OTR_DEPARTMENT_PREFIX}%"]},
		fields=["name", "department", "employment_type"],
	)


def is_otr_full_time(employment_type):
	return " ".join((employment_type or "").lower().replace("-", " ").split()).startswith("full time")


def is_project_employee(employee):
	return (
		(employee.get("department") or "").startswith(OTR_DEPARTMENT_PREFIX)
		and (employee.get("employment_type") or "").strip().lower() in PROJECT_EMPLOYMENT_TYPES
	)


def apply_project_activity(salary, amounts, earning_keys, activity):
	salary = dict(salary, assignment_gross=activity["gross"], perm_gross=0,
		contract_gross=activity["gross"], gross_pay=activity["gross"],
		payment_days=0, payable_days=0, gross_source="otr_activity")
	amounts = dict(amounts)
	# Arrears (e.g. visits from the previous cycle) are paid on top of activity pay.
	keep = {"arrear", "arrear_2"}
	for key in (*earning_keys, "leave_ded", "fuel_ded"):
		if key not in keep:
			amounts[key] = 0
	return salary, amounts


def project_activity_for_sheet(company, start_date, end_date, employees):
	if not uses_otr_cycles(company, end_date) or not frappe.db.has_column("Variable Components Period", "otr_activity_snapshot"):
		return {}
	period = frappe.db.get_value(
		"Variable Components Period", dict(company=company, start_date=start_date, end_date=end_date),
		["status", "otr_activity_snapshot"], as_dict=True,
	)
	if period and period.status in {"Pending COO Approval", "Approved", "Finalized"}:
		return json.loads(period.otr_activity_snapshot or "{}")
	return get_activity_pay(company, start_date, end_date, [
		employee.name for employee in employees if is_project_employee(employee)
	])


def approved_activity_for_slip(employee, company, start_date, end_date):
	if not uses_otr_cycles(company, end_date) or not frappe.db.has_column("Variable Components Period", "otr_activity_snapshot"):
		return None
	period = frappe.db.get_value(
		"Variable Components Period", dict(company=company, start_date=start_date, end_date=end_date),
		["status", "otr_activity_snapshot"], as_dict=True,
	)
	if period and period.status in {"Approved", "Finalized"}:
		activity = json.loads(period.otr_activity_snapshot or "{}").get(employee)
		if activity is not None:
			return activity
	emp = frappe.get_cached_doc("Employee", employee)
	if is_project_employee(emp):
		frappe.throw(_("Generate this OTR project salary slip from the approved 23–22 payroll period."))
	if (emp.department or "").startswith(OTR_DEPARTMENT_PREFIX):
		from tif_customization.tif_customization.page.variable_components.variable_components_roster import scoped_payroll_ids

		if not scoped_payroll_ids(company, start_date, end_date, [employee]):
			frappe.throw(_("This OTR employee belongs to another payroll cycle."))
	return None


def get_activity_pay(company, start_date, end_date, employee_ids):
	"""Return submitted, rated activities and their gross pay for each employee."""
	employee_ids = set(employee_ids)
	result = {employee: {"count": 0, "gross": 0, "activities": []} for employee in employee_ids}
	if not employee_ids:
		return result

	start_date = getdate(start_date)
	end_date = min(getdate(end_date), getdate(today()))
	if end_date < start_date:
		return result

	rates = defaultdict(list)
	for charge in frappe.get_all(
		"OTR Activity Charge",
		filters={"company": company, "effective_from": ["<=", end_date]},
		fields=["activity_type", "effective_from", "rate", "name", "daily_limit_group", "max_per_day"],
		order_by="effective_from asc",
	):
		rates[charge.activity_type].append(charge)
	if not rates:
		return result
	effective_dates = {activity: [r.effective_from for r in history] for activity, history in rates.items()}

	owners = _officer_owners(employee_ids)
	if not owners:
		return result
	employees = {
		row.name: row
		for row in frappe.get_all(
			"Employee",
			filters={"company": company, "name": ["in", sorted(employee_ids)]},
			fields=["name", "date_of_joining", "relieving_date"],
		)
	}
	totals = defaultdict(Decimal)
	paid_per_day = defaultdict(int)
	visits = []
	for visit in _submitted_visits(owners, rates, start_date, end_date):
		activity_date = FieldVisit.get_visit_date(visit)
		if activity_date:
			visits.append((getdate(activity_date), visit.name, visit))
	# Fixed order so the daily limit always pays the same activities.
	visits.sort(key=lambda item: (item[0], item[1]))
	for activity_date, _name, visit in visits:
		employee = employees.get(owners[visit.owner])
		if not employee:
			continue
		if not (
			max(start_date, employee.date_of_joining or start_date)
			<= activity_date
			<= min(end_date, employee.relieving_date or end_date)
		):
			continue
		rate_index = bisect_right(effective_dates[visit.type], activity_date) - 1
		if rate_index < 0:
			continue
		charge = rates[visit.type][rate_index]
		rate = Decimal(str(charge.rate or 0))
		if rate <= 0:
			continue
		limit = charge.max_per_day or 0
		if limit > 0:
			day_key = (employee.name, activity_date, (charge.daily_limit_group or visit.type).strip().lower())
			if paid_per_day[day_key] >= limit:
				result[employee.name]["over_daily_limit"] = result[employee.name].get("over_daily_limit", 0) + 1
				continue
			paid_per_day[day_key] += 1

		result[employee.name]["activities"].append({
			"visit": visit.name,
			"date": activity_date,
			"type": visit.type,
			"charge": charge.name,
			"rate": float(rate),
		})
		totals[employee.name] += rate

	for employee, total in totals.items():
		row = result[employee]
		row["activities"].sort(key=lambda item: (item["date"], item["visit"]))
		row["count"] = len(row["activities"])
		row["gross"] = float(total)
	return result


def _officer_owners(employee_ids):
	# The Field Visit portal assigns owner to the credited officer, including proxy submissions.
	users = frappe.get_all(
		"Field Officer", filters={"employee": ["in", sorted(employee_ids)], "user": ["is", "set"]}, pluck="user"
	)
	if not users:
		return {}
	by_user = defaultdict(set)
	for row in frappe.get_all(
		"Field Officer",
		filters={"user": ["in", sorted(set(users))], "employee": ["is", "set"]},
		fields=["user", "employee"],
	):
		by_user[row.user].add(row.employee)
	return {user: next(iter(ids)) for user, ids in by_user.items() if len(ids) == 1}


def _submitted_visits(owners, rates, start_date, end_date):
	visit = frappe.qb.DocType("Field Visit")
	query = (
		frappe.qb.from_(visit)
		.select(visit.name, visit.owner, visit.type, *(visit[field] for field in (*DATE_FIELDS, *TIMESTAMP_FIELDS)))
		.where((visit.docstatus == 1) & visit.owner.isin(sorted(owners)) & visit.type.isin(sorted(rates)))
	)
	# A Field Visit uses different date fields depending on its type. Limit candidates
	# by all possible date fields, then use the DocType's canonical activity date.
	date_scope = visit[DATE_FIELDS[0]][start_date:end_date]
	for field in DATE_FIELDS[1:]:
		date_scope |= visit[field][start_date:end_date]
	for field in TIMESTAMP_FIELDS:
		date_scope |= (visit[field] >= start_date) & (visit[field] < end_date + timedelta(days=1))
	query = query.where(date_scope)
	if frappe.db.exists("DocType", "Field Visit Approval Request"):
		approval = frappe.qb.DocType("Field Visit Approval Request")
		pending = (
			frappe.qb.from_(approval)
			.select(approval.field_visit)
			.where(approval.field_visit.isnotnull() & (Coalesce(approval.status, "") != "Approved"))
		)
		query = query.where(visit.name.notin(pending))
	return query.run(as_dict=True)
