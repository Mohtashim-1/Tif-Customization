# Copyright (c) 2026, TIF Customization and contributors
# License: MIT
"""SME period summary — Marketing / Meetings / M&E / Training + Score (UAT)."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import cint, flt, get_first_day, getdate, today

from tif_customization.tif_customization.field_visit_permissions import (
	_name_variants,
	can_view_all_field_visits,
	expand_staff_tokens,
	get_team_employee_rows,
	get_team_match_values,
	visit_day_sql as _visit_day_sql,
)
from tif_customization.tif_customization.field_visit_travel_cost import (
	aggregate_visit_expenses_by_staff,
)
from tif_customization.tif_customization.page.smes_target_base___k.smes_target_base_kpi_config import (
	REGION_KEYS,
	REGION_LABELS,
)
from tif_customization.tif_customization.page.sme_kpi_details.sme_kpi_details import (
	_enriched_actuals,
)
from tif_customization.tif_customization.page.smes_target_base___k.smes_target_base___k import (
	_count_actuals,
	_fiscal_year_start,
)
from tif_customization.tif_customization.sme_kpi_policy import (
	averaged_rows,
	collect_actuals,
	outcome_percent,
	overall_percent,
	per_day_points,
	region_label,
	resolve_working_days,
	score_actuals,
	resolve_staff_days,
	weights_percent,
	with_yearly_actuals,
)

SME_DESIGNATION = "School Marketing Executive"

# Activity types that roll into the summary columns / visited days
SUMMARY_TYPES = ("Marketing", "Visits", "Meeting", "M&E", "Training", "Workshop", "Workshop Arranged")

# Target Base KPI counts shown as extra columns (click-through uses `metric`)
KPI_COLUMNS = (
	{"key": "visits", "label": "Total Visits", "metric": "visits"},
	{"key": "half_day_workshop", "label": "Half Day WS", "metric": "half_day_workshop"},
	{"key": "full_day_session", "label": "Full Day Session", "metric": "full_day_session"},
	{"key": "meeting_ulama", "label": "Ulama / Educationist", "metric": "meeting_ulama"},
	{"key": "teachers_training_meeting", "label": "Teachers Training", "metric": "teachers_training_meeting"},
	{"key": "headoffice_visit", "label": "Head / Regional Office", "metric": "headoffice_visit"},
	{"key": "academic_task", "label": "Academic", "metric": "academic_task"},
	{"key": "co_curricular", "label": "Co-curricular", "metric": "co_curricular"},	
)
KPI_KEYS = tuple(c["key"] for c in KPI_COLUMNS)


def _supervisor_subordinate_ids(supervisor: str) -> set[str]:
	"""Team under a field supervisor, including the supervisor's own Employee row."""
	supervisor = (supervisor or "").strip()
	if not supervisor:
		return set()
	from tif_customization.tif_customization.doctype.field_officer.field_officer import (
		get_field_supervisor_subordinate_employees,
		resolve_supervisor_field_officer,
	)

	ids = set(get_field_supervisor_subordinate_employees(supervisor))
	supervisor_fo = resolve_supervisor_field_officer(supervisor)
	if supervisor_fo:
		emp = frappe.db.get_value("Field Officer", supervisor_fo, "employee")
		if emp:
			ids.add(emp)
	return ids


def _supervisor_label(supervisor: str) -> str:
	supervisor = (supervisor or "").strip()
	if not supervisor:
		return ""
	from tif_customization.tif_customization.page.supervisor_target_ba.supervisor_target_ba import (
		_get_supervisor_info,
	)

	return (_get_supervisor_info(supervisor).get("label") or supervisor).strip()


def _list_field_supervisors() -> list[dict]:
	"""Field Officer supervisors (typically 3 regional leads with FO teams)."""
	from tif_customization.tif_customization.doctype.field_officer.field_officer import (
		list_field_supervisors,
	)

	return list_field_supervisors(SME_DESIGNATION)


def _supervisor_stats(supervisors: list[dict] | None = None) -> dict:
	supervisors = supervisors if supervisors is not None else _list_field_supervisors()
	sme_supervisors = [s for s in supervisors if cint(s.get("sme_count") or 0) > 0]
	return {
		"total": len(supervisors),
		"sme_supervisors": len(sme_supervisors),
		"total_field_staff": sum(cint(s.get("team_size") or 0) for s in supervisors),
		"total_field_officers": sum(cint(s.get("field_officer_count") or 0) for s in supervisors),
		"total_smes": sum(cint(s.get("sme_count") or 0) for s in supervisors),
	}


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_sme_employee_query(doctype, txt, searchfield, start, page_len, filters):
	"""Link query for SME filter — optionally limited to a supervisor's subordinates."""
	filters = filters if isinstance(filters, dict) else {}
	supervisor = (filters.get("supervisor") or "").strip()
	conditions = ["status = 'Active'", "designation = %s"]
	values = [SME_DESIGNATION]

	if supervisor:
		sub_ids = _supervisor_subordinate_ids(supervisor)
		if not sub_ids:
			return []
		placeholders = ", ".join(["%s"] * len(sub_ids))
		conditions.append(f"name IN ({placeholders})")
		values.extend(sorted(sub_ids))

	if txt:
		conditions.append("(employee_name LIKE %s OR name LIKE %s)")
		values.extend([f"%{txt}%", f"%{txt}%"])

	return frappe.db.sql(
		f"""
		SELECT name, employee_name, designation
		FROM `tabEmployee`
		WHERE {" AND ".join(conditions)}
		ORDER BY employee_name
		LIMIT %s OFFSET %s
		""",
		tuple(values) + (page_len, start),
	)


@frappe.whitelist()
def get_expense_drilldown(filters=None):
	"""Expense Claims + Field Visit travel costs for SMEs in the report period."""
	if not frappe.has_permission("Field Visit", "read") and not frappe.has_permission(
		"Expense Claim", "read"
	):
		frappe.throw(_("You are not permitted to view expense data."))

	filters = _parse_filters(filters)
	from_date, to_date = _resolve_dates(filters)
	staff_rows = _get_sme_staff(filters)
	if not staff_rows:
		return {"rows": [], "count": 0, "total": 0.0, "from_date": str(from_date), "to_date": str(to_date)}

	key_to_name = {
		s["key"]: s.get("employee_name") or s.get("user_id") or s.get("employee") for s in staff_rows
	}
	emp_ids = [s["employee"] for s in staff_rows if s.get("employee")]
	rows = []
	total = 0.0

	if emp_ids and frappe.has_permission("Expense Claim", "read"):
		try:
			claims = frappe.db.sql(
				"""
				SELECT
					ec.name,
					ec.employee,
					ec.employee_name,
					ec.posting_date,
					COALESCE(ec.total_claimed_amount, ec.grand_total, 0) AS amount,
					ec.approval_status
				FROM `tabExpense Claim` ec
				WHERE ec.employee IN %(emps)s
				AND ec.docstatus = 1
				AND ec.posting_date BETWEEN %(from_date)s AND %(to_date)s
				ORDER BY ec.posting_date DESC, ec.name DESC
				LIMIT 1000
				""",
				{"emps": tuple(emp_ids), "from_date": from_date, "to_date": to_date},
				as_dict=True,
			)
		except Exception:
			claims = []
		for c in claims:
			amt = flt(c.amount)
			total += amt
			rows.append(
				{
					"source": _("Expense Claim"),
					"name": c.name,
					"employee": c.employee,
					"employee_name": c.employee_name or c.employee,
					"posting_date": str(c.posting_date) if c.posting_date else "",
					"amount": flt(amt, 2),
					"status": c.approval_status or "",
					"url": f"/app/expense-claim/{c.name}",
				}
			)

	if frappe.has_permission("Field Visit", "read"):
		for fv in _field_visit_expense_rows(from_date, to_date, staff_rows):
			amt = flt(fv.get("amount"))
			total += amt
			staff_key = fv.get("staff_key")
			rows.append(
				{
					"source": fv.get("source") or _("Field Visit"),
					"name": fv.get("name"),
					"employee": staff_key or "",
					"employee_name": fv.get("employee_name") or key_to_name.get(staff_key) or "",
					"posting_date": fv.get("posting_date") or "",
					"amount": flt(amt, 2),
					"status": fv.get("status") or "",
					"url": fv.get("url") or "",
				}
			)

	rows.sort(key=lambda r: (r.get("posting_date") or "", r.get("name") or ""), reverse=True)
	rows = rows[:1000]

	return {
		"rows": rows,
		"count": len(rows),
		"total": flt(total, 2),
		"from_date": str(from_date),
		"to_date": str(to_date),
	}


@frappe.whitelist()
def get_report_data(filters=None):
	if not frappe.has_permission("Field Visit", "read"):
		frappe.throw(_("You are not permitted to view Field Visit data."))

	filters = _parse_filters(filters)
	from_date, to_date = _resolve_dates(filters)
	working_days = resolve_working_days(filters, from_date, to_date)
	region = (filters.get("region") or "karachi").strip().lower()
	if region not in REGION_KEYS:
		region = "karachi"

	supervisor = (filters.get("supervisor") or "").strip()
	supervisors = _list_field_supervisors()
	supervisor_stats = _supervisor_stats(supervisors)
	staff_rows = _get_sme_staff(filters)
	fy_start_year = cint(_fiscal_year_start(to_date.year, to_date.month))
	ytd_from = getdate(f"{fy_start_year}-07-01")
	if ytd_from > to_date:
		ytd_from = from_date
	visit_stats = _load_visit_stats(from_date, to_date, staff_rows)
	expenses = _load_expenses(from_date, to_date, staff_rows)

	expected_points_by_region = {rk: working_days * per_day_points(rk) for rk in REGION_KEYS}
	default_expected = expected_points_by_region.get(region) or expected_points_by_region["karachi"]
	rows = []
	totals = defaultdict(float)

	for staff in staff_rows:
		key = staff["key"]
		stats = visit_stats.get(key) or {}
		followup = cint(stats.get("followup") or 0)
		new = cint(stats.get("new") or 0)
		meetings = cint(stats.get("meetings") or 0)
		active = cint(stats.get("active") or 0)
		inactive = cint(stats.get("inactive") or 0)
		me = cint(stats.get("me") or 0)
		schools = cint(stats.get("schools") or 0)
		participants = cint(stats.get("participants") or 0)
		visited_days = cint(stats.get("visited_days") or 0)
		# Grand Total = Marketing + Meetings + all M&E visits (not training schools/participants)
		grand_total = followup + new + meetings + me
		expense_amt = flt(expenses.get(key) or 0)
		staff_working_days, working_days_note, departed = resolve_staff_days(filters, from_date, to_date, staff)
		difference = visited_days - staff_working_days

		staff_region = _staff_region(staff) or region
		per_day = per_day_points(staff_region)
		staff_expected = staff_working_days * per_day
		earned_points, score_pct, actuals = _compute_score(
			staff, from_date, to_date, staff_region, staff_expected, stats
		)
		breakdown = _points_breakdown(actuals, staff_region)

		row = {
			"employee": staff.get("employee"),
			"employee_name": staff.get("employee_name"),
			"division": staff.get("division") or "",
			"region": staff_region,
			"region_label": REGION_LABELS.get(staff_region, staff_region),
			"user_id": staff.get("user_id"),
			"label": f"SME - {staff.get('employee_name') or staff.get('user_id') or staff.get('employee')}",
			"followup": followup,
			"new": new,
			"meetings": meetings,
			"active": active,
			"inactive": inactive,
			"me": me,
			"schools": schools,
			"participants": participants,
			"grand_total": grand_total,
			"expenses": expense_amt,
			"visited_days": visited_days,
			"difference": difference,
			"total_points": flt(staff_expected, 2),
			"earned_points": flt(earned_points, 2),
			"percentage": flt(score_pct, 2),
			"score": score_pct,
			"score_points": flt(earned_points, 2),
			"score_pct": flt(score_pct, 2),
			"working_days": staff_working_days,
			"working_days_note": working_days_note,
			"departed": 1 if departed else 0,
			"per_day_points": per_day,
			"points_breakdown": breakdown,
		}
		for col in KPI_COLUMNS:
			row[col["key"]] = cint(actuals.get(col["key"]) or 0)
		row["visits"] = cint(actuals.get("all_visits") or 0)
		ytd_actuals = _outcome_actuals(staff, ytd_from, to_date)
		outcome_pct = outcome_percent(staff_region or "karachi", ytd_actuals)
		row["points_breakdown"] = _points_breakdown(
			with_yearly_actuals(actuals, ytd_actuals, staff_region), staff_region
		)
		row["activity_pct"] = flt(score_pct, 2)
		row["outcome_pct"] = flt(outcome_pct, 2)
		row["overall_pct"] = flt(overall_percent(score_pct, outcome_pct), 2)
		row["percentage"] = row["overall_pct"]
		row["score"] = row["overall_pct"]
		rows.append(row)
		for k in (
			"followup",
			"new",
			"meetings",
			"active",
			"inactive",
			"me",
			"schools",
			"participants",
			"grand_total",
			"expenses",
			"visited_days",
			"difference",
			"total_points",
			"earned_points",
			"score",
			"score_points",
			*KPI_KEYS,
		):
			totals[k] += flt(row.get(k) or 0)

	rows.sort(key=lambda r: (-flt(r.get("percentage") or 0), (r.get("employee_name") or "").lower()))

	money_or_points = ("expenses", "score_points", "total_points", "earned_points")
	totals_out = {
		k: (flt(v, 2) if k in money_or_points else cint(v))
		for k, v in totals.items()
		if k not in ("score",)
	}
	totals_out["activity_pct"] = flt(
		(totals.get("earned_points", 0) / totals.get("total_points", 0) * 100)
		if totals.get("total_points")
		else 0,
		2,
	)
	if len(rows) == 1:
		working_days = rows[0]["working_days"]
	overall_vals = [flt(r.get("overall_pct")) for r in averaged_rows(rows)]
	totals_out["percentage"] = flt(sum(overall_vals) / len(overall_vals), 2) if overall_vals else 0
	totals_out["overall_pct"] = totals_out["percentage"]
	outcome_vals = [flt(r.get("outcome_pct")) for r in averaged_rows(rows)]
	totals_out["outcome_pct"] = flt(sum(outcome_vals) / len(outcome_vals), 2) if outcome_vals else 0
	totals_out["score"] = totals_out["percentage"]
	totals_out["points_breakdown"] = _sum_points_breakdown(rows)
	totals_out["working_days"] = working_days
	visited_days_max = max((cint(r.get("visited_days") or 0) for r in rows), default=0)
	totals_out["visited_days"] = visited_days_max
	expense_total = flt(sum(flt(r.get("expenses") or 0) for r in rows), 2)
	totals_out["expenses"] = expense_total

	return {
		"from_date": str(from_date),
		"to_date": str(to_date),
		"working_days": working_days,
		"kpi_weights": weights_percent(),
		"supervisor": supervisor,
		"supervisor_label": _supervisor_label(supervisor) if supervisor else "",
		"supervisors": supervisors,
		"supervisor_stats": supervisor_stats,
		"region": region,
		"region_label": REGION_LABELS.get(region, region),
		"expected_points": flt(default_expected, 2),
		"points_guide": [
			{
				"key": rk,
				"label": REGION_LABELS[rk],
				"per_day": per_day_points(rk),
			}
			for rk in REGION_KEYS
		],
		"rows": rows,
		"totals": totals_out,
		"kpi_columns": list(KPI_COLUMNS),
		"kpis": {
			"followup": cint(totals.get("followup") or 0),
			"new": cint(totals.get("new") or 0),
			"meetings": cint(totals.get("meetings") or 0),
			"active": cint(totals.get("active") or 0),
			"inactive": cint(totals.get("inactive") or 0),
			"me": cint(totals.get("me") or 0),
			"schools": cint(totals.get("schools") or 0),
			"participants": cint(totals.get("participants") or 0),
			"expenses": expense_total,
			"visited_days": visited_days_max,
			"grand_total": cint(totals.get("grand_total") or 0),
			"visits": cint(totals.get("visits") or 0),
			"half_day_workshop": cint(totals.get("half_day_workshop") or 0),
			"full_day_session": cint(totals.get("full_day_session") or 0),
			"meeting_ulama": cint(totals.get("meeting_ulama") or 0),
			"teachers_training_meeting": cint(totals.get("teachers_training_meeting") or 0),
			"headoffice_visit": cint(totals.get("headoffice_visit") or 0),
			"academic_task": cint(totals.get("academic_task") or 0),
			"co_curricular": cint(totals.get("co_curricular") or 0),
			"marketing": cint(totals.get("followup") or 0) + cint(totals.get("new") or 0),
			"me": cint(totals.get("me") or 0),
			"training": cint(totals.get("half_day_workshop") or 0)
			+ cint(totals.get("full_day_session") or 0),
			"school_visits": cint(totals.get("followup") or 0)
			+ cint(totals.get("new") or 0)
			+ cint(totals.get("me") or 0),
			"total_points": flt(totals.get("total_points") or 0, 2),
			"earned_points": flt(totals.get("earned_points") or 0, 2),
			"percentage": totals_out["percentage"],
			"sme_count": len(rows),
			"supervisor_count": cint(supervisor_stats.get("total") or 0),
			"sme_supervisor_count": cint(supervisor_stats.get("sme_supervisors") or 0),
		},
		"regions": [{"key": rk, "label": REGION_LABELS[rk]} for rk in REGION_KEYS],
	}


def _parse_filters(filters):
	if isinstance(filters, str):
		try:
			return json.loads(filters) or {}
		except Exception:
			return {}
	return filters or {}


def _resolve_dates(filters):
	"""Resolve Visit From / Visit To Date (filters Field Visit by visit date)."""
	report_day = getdate(today())
	# Accept either from_date/to_date or visit_from_date/visit_to_date
	from_raw = filters.get("visit_from_date") or filters.get("from_date")
	to_raw = filters.get("visit_to_date") or filters.get("to_date")
	from_date = getdate(from_raw or get_first_day(report_day))
	to_date = getdate(to_raw or report_day)
	if from_date > to_date:
		frappe.throw(_("Visit From Date cannot be after Visit To Date."))
	return from_date, to_date


def _weekday_count(from_date, to_date):
	"""Mon–Fri days in range (inclusive)."""
	n = 0
	cur = from_date
	while cur <= to_date:
		if cur.weekday() < 5:
			n += 1
		cur += timedelta(days=1)
	return n or 1


def _get_sme_staff(filters):
	"""Active SMEs plus every Active Field Officer, including those without an Active Employee."""
	employee_filter = (filters.get("employee") or "").strip() or None
	emp_fields = ["name", "employee_name", "user_id", "department", "status"]
	rows = frappe.get_all(
		"Employee",
		filters={"status": "Active", "designation": SME_DESIGNATION},
		fields=["name", "employee_name", "user_id", "department"],
		order_by="employee_name asc",
	)
	seen = {r.name for r in rows}
	seen_users = {r.user_id for r in rows if r.user_id}

	if frappe.db.exists("DocType", "Field Officer"):
		officers = frappe.get_all(
			"Field Officer",
			filters={"status": "Active"},
			fields=["name", "employee", "user", "name1"],
			order_by="name1 asc",
		)
		officers.sort(key=lambda fo: (0 if fo.employee else 1, fo.name1 or fo.name or ""))
		for fo in officers:
			if fo.user and fo.user in seen_users and not fo.employee:
				continue
			emp = None
			if fo.employee:
				emp = frappe.db.get_value("Employee", fo.employee, emp_fields, as_dict=True)
			if not emp and fo.user:
				emp = frappe.db.get_value("Employee", {"user_id": fo.user}, emp_fields, as_dict=True)
			if emp and emp.name in seen:
				if emp.user_id:
					seen_users.add(emp.user_id)
				continue
			if emp:
				rows.append(emp)
				seen.add(emp.name)
				if emp.user_id:
					seen_users.add(emp.user_id)
				continue
			if fo.user and fo.user in seen_users:
				continue
			key = fo.name
			rows.append(
				frappe._dict(
					{
						"name": key,
						"employee_name": fo.name1 or fo.user or fo.name,
						"user_id": fo.user,
						"department": None,
						"status": "Active",
					}
				)
			)
			seen.add(key)
			if fo.user:
				seen_users.add(fo.user)

	if not can_view_all_field_visits():
		allowed = {e.get("name") for e in get_team_employee_rows(include_self=True)}
		team_vals = {v.lower() for v in get_team_match_values()}
		rows = [
			r
			for r in rows
			if r.name in allowed
			or (r.user_id and r.user_id.lower() in team_vals)
			or (r.employee_name and r.employee_name.lower() in team_vals)
		]

	supervisor_filter = (filters.get("supervisor") or "").strip()
	if supervisor_filter:
		subordinate_ids = _supervisor_subordinate_ids(supervisor_filter)
		rows = [r for r in rows if r.name in subordinate_ids]

	if employee_filter:
		rows = [r for r in rows if r.name == employee_filter]

	# Prefetch User full_name for owner matching
	user_ids = [r.user_id for r in rows if r.user_id]
	full_names = {}
	if user_ids:
		for u in frappe.get_all(
			"User", filters={"name": ["in", user_ids]}, fields=["name", "full_name"]
		):
			full_names[u.name] = u.full_name

	result = []
	officer_map = _field_officer_map([r.name for r in rows], [r.user_id for r in rows if r.user_id])
	for r in rows:
		fo = officer_map.get(r.name) or officer_map.get(r.user_id) or {}
		match_values = _staff_match_values(r, full_names.get(r.user_id))
		if fo.get("name1"):
			match_values.add(fo["name1"])
			match_values.add(str(fo["name1"]).strip().lower())
		employee = r.name if str(r.name or "").startswith("HR-EMP-") else (fo.get("employee") or None)
		result.append(
			{
				"key": r.name,
				"employee": employee,
				"employee_name": r.employee_name,
				"user_id": r.user_id,
				"department": r.department,
				"division": fo.get("division") or "",
				"match_values": match_values,
			}
		)
	return result


def _field_officer_map(employees, user_ids):
	"""Map employee/user → Field Officer division."""
	out = {}
	if not frappe.db.exists("DocType", "Field Officer"):
		return out
	filters = {"status": "Active"}
	rows = frappe.get_all(
		"Field Officer",
		filters=filters,
		fields=["name", "name1", "employee", "user", "division"],
	)
	emp_set = set(employees or [])
	user_set = set(user_ids or [])
	rows.sort(key=lambda r: (0 if r.employee else 1, r.name or ""))
	for r in rows:
		payload = {
			"division": r.division,
			"officer": r.name,
			"name1": r.name1,
			"employee": r.employee,
		}
		if r.employee and r.employee in emp_set:
			out[r.employee] = payload
		if r.user and r.user in user_set:
			prev = out.get(r.user)
			if prev and prev.get("employee") and not r.employee:
				continue
			out[r.user] = payload
		if r.name:
			out[r.name] = payload
	return out


def _staff_region(staff):
	from tif_customization.tif_customization.doctype.field_officer.field_officer import division_to_region

	div = (staff or {}).get("division") or ""
	region = division_to_region(div)
	if region:
		return region
	# Fallback resolve by employee / user
	if not frappe.db.exists("DocType", "Field Officer"):
		return None
	from tif_customization.tif_customization.doctype.field_officer.field_officer import get_officer_region

	meta = get_officer_region(
		employee=staff.get("employee"),
		user=staff.get("user_id"),
		staff_name=staff.get("employee_name"),
	)
	return (meta or {}).get("region")


def _staff_match_values(emp, user_full_name=None) -> set[str]:
	vals = set()
	for v in (emp.name, emp.user_id, emp.employee_name, user_full_name):
		if not v:
			continue
		vals.add(str(v).strip())
		vals.add(str(v).strip().lower())
	if emp.employee_name:
		vals.update(_name_variants(emp.employee_name))
	if user_full_name:
		vals.update(_name_variants(user_full_name))
	return {v for v in vals if v}


def _load_visit_stats(from_date, to_date, staff_rows):
	"""Aggregate Field Visit counts per SME key."""
	if not staff_rows:
		return {}

	index = {}
	for s in staff_rows:
		for v in s["match_values"]:
			index[str(v).strip().lower()] = s["key"]

	visit_day = _visit_day_sql("fv")
	rows = frappe.db.sql(
		f"""
		SELECT
			fv.name,
			fv.type,
			fv.owner,
			fv.visit_by,
			fv.me_visit_by,
			fv.mt_visit_by,
			fv.training_entry_filled_by,
			fv.training_trainer_name,
			fv.marketing_visit_category,
			fv.me_activity_status,
			COALESCE(fv.training_no_of_schools_attended, 0) AS schools,
			COALESCE(fv.training_no_of_participants, 0) AS participants,
			{visit_day} AS visit_day
		FROM `tabField Visit` fv
		WHERE fv.docstatus = 1
		AND fv.type IN %(types)s
		AND {visit_day} IS NOT NULL
		AND {visit_day} BETWEEN %(from_date)s AND %(to_date)s
		""",
		{"from_date": from_date, "to_date": to_date, "types": SUMMARY_TYPES},
		as_dict=True,
	)

	stats = {
		s["key"]: {
			"followup": 0,
			"new": 0,
			"meetings": 0,
			"active": 0,
			"inactive": 0,
			"me": 0,
			"schools": 0,
			"participants": 0,
			"trainings": 0,
			"_days": set(),
		}
		for s in staff_rows
	}

	for row in rows:
		staff_key = _resolve_staff_key(row, index)
		if not staff_key:
			continue
		bucket = stats[staff_key]
		vtype = row.get("type") or ""

		if vtype in ("Marketing", "Visits"):
			cat = (row.get("marketing_visit_category") or "").strip()
			if cat == "New":
				bucket["new"] += 1
			elif cat in ("Followup & Other Visits", "TPS Visits"):
				bucket["followup"] += 1
			elif not cat:
				# Blank category is treated as Followup & Other (common on older entries)
				bucket["followup"] += 1
			else:
				bucket["followup"] += 1
		elif vtype == "Meeting":
			bucket["meetings"] += 1
		elif vtype == "M&E":
			bucket["me"] += 1
			status = _norm_me_status(row.get("me_activity_status"))
			if status == "active":
				bucket["active"] += 1
			elif status == "inactive":
				bucket["inactive"] += 1
		elif vtype in ("Training", "Workshop", "Workshop Arranged"):
			bucket["schools"] += cint(row.get("schools") or 0)
			bucket["participants"] += cint(row.get("participants") or 0)
			bucket["trainings"] += 1

		if row.get("visit_day"):
			bucket["_days"].add(str(row.visit_day))

	for key, bucket in stats.items():
		bucket["visited_days"] = len(bucket.pop("_days"))

	return stats


def _norm_me_status(value) -> str:
	"""Normalize Active / Inactive / In-Active."""
	raw = (value or "").strip().lower().replace("-", " ").replace("_", " ")
	raw = " ".join(raw.split())
	if raw == "active":
		return "active"
	if raw in ("inactive", "in active"):
		return "inactive"
	return ""


def _resolve_staff_key(row, index):
	vtype = row.get("type") or ""
	candidates = []
	if vtype in ("Marketing", "Visits"):
		candidates.extend([row.get("visit_by"), row.get("owner")])
	elif vtype == "M&E":
		candidates.extend([row.get("me_visit_by"), row.get("visit_by"), row.get("owner")])
	elif vtype == "Meeting":
		candidates.extend([row.get("mt_visit_by"), row.get("owner")])
	elif vtype in ("Training", "Workshop", "Workshop Arranged"):
		candidates.extend(
			[row.get("training_trainer_name"), row.get("training_entry_filled_by"), row.get("owner")]
		)
	else:
		candidates.extend(
			[
				row.get("visit_by"),
				row.get("me_visit_by"),
				row.get("mt_visit_by"),
				row.get("training_entry_filled_by"),
				row.get("owner"),
			]
		)

	for c in candidates:
		if not c:
			continue
		key = index.get(str(c).strip().lower())
		if key:
			return key
	return None


def _staff_key_index(staff_rows):
	index = {}
	for s in staff_rows:
		for v in s.get("match_values") or []:
			index[str(v).strip().lower()] = s["key"]
	return index


def _field_visit_expense_rows(from_date, to_date, staff_rows):
	"""One row per staff visit-day that has recorded travel_cost. Blank KM is not estimated."""
	if not staff_rows:
		return []

	index = _staff_key_index(staff_rows)
	visit_day = _visit_day_sql("fv")
	key_to_name = {
		s["key"]: s.get("employee_name") or s.get("user_id") or s.get("employee") for s in staff_rows
	}

	try:
		rows = frappe.db.sql(
			f"""
			SELECT
				fv.name,
				fv.type,
				fv.owner,
				fv.visit_by,
				fv.me_visit_by,
				fv.mt_visit_by,
				fv.training_entry_filled_by,
				fv.training_trainer_name,
				COALESCE(fv.travel_cost, 0) AS travel_cost,
				{visit_day} AS visit_day
			FROM `tabField Visit` fv
			WHERE fv.docstatus = 1
			AND {visit_day} IS NOT NULL
			AND {visit_day} BETWEEN %(from_date)s AND %(to_date)s
			ORDER BY {visit_day}, fv.name
			""",
			{"from_date": from_date, "to_date": to_date},
			as_dict=True,
		)
	except Exception:
		return []

	day_totals: dict[tuple[str, str], float] = {}
	day_sample: dict[tuple[str, str], dict] = {}
	for row in rows:
		staff_key = _resolve_staff_key(row, index)
		if not staff_key or not row.get("visit_day"):
			continue
		day_key = (staff_key, str(row.visit_day))
		day_totals[day_key] = day_totals.get(day_key, 0.0) + flt(row.get("travel_cost"))
		day_sample.setdefault(day_key, row)

	out = []
	for day_key, explicit in day_totals.items():
		if explicit <= 0:
			continue
		staff_key, day = day_key
		row = day_sample[day_key]
		amt = explicit
		status = row.get("type") or ""
		source = _("Field Visit")

		out.append(
			{
				"source": source,
				"name": row.get("name"),
				"staff_key": staff_key,
				"employee_name": key_to_name.get(staff_key) or "",
				"posting_date": day,
				"amount": flt(amt, 2),
				"status": status,
				"url": f"/app/field-visit/{row.get('name')}",
			}
		)
	return out


def _load_expenses(from_date, to_date, staff_rows):
	"""Expense Claims plus recorded Field Visit travel_cost only. Blank KM is Rs 0."""
	result = {s["key"]: 0.0 for s in staff_rows}
	if not staff_rows:
		return result

	fv_totals = aggregate_visit_expenses_by_staff(
		from_date,
		to_date,
		staff_rows,
		visit_day_sql=_visit_day_sql("fv"),
		resolve_staff_key=_resolve_staff_key,
		staff_key_index=_staff_key_index,
		estimate_if_blank=False,
	)
	for key, amt in fv_totals.items():
		if key in result:
			result[key] += flt(amt)

	emp_ids = [s["employee"] for s in staff_rows if s.get("employee")]
	if emp_ids:
		try:
			claims = frappe.db.sql(
				"""
				SELECT employee,
					COALESCE(total_claimed_amount, grand_total, 0) AS amount
				FROM `tabExpense Claim`
				WHERE employee IN %(emps)s
				AND docstatus = 1
				AND posting_date BETWEEN %(from_date)s AND %(to_date)s
				""",
				{"emps": tuple(emp_ids), "from_date": from_date, "to_date": to_date},
				as_dict=True,
			)
		except Exception:
			claims = []
		for c in claims:
			if c.employee in result:
				result[c.employee] += flt(c.amount)

	return result


def _outcome_actuals(staff, ytd_from, to_date):
	staff_token = (staff.get("user_id") or staff.get("employee_name") or staff.get("employee") or "").strip()
	tokens = set(staff.get("match_values") or [])
	if staff_token:
		tokens.update(expand_staff_tokens(staff_token))
	if staff.get("employee"):
		tokens.update(expand_staff_tokens(staff["employee"]))
	ytd = (
		_enriched_actuals(ytd_from, to_date, staff_token, list(tokens))
		if (staff_token or tokens)
		else {}
	)
	return ytd


def _outcome_pct(staff, ytd_from, to_date, region):
	return outcome_percent(region or "karachi", _outcome_actuals(staff, ytd_from, to_date))


def _compute_score(staff, from_date, to_date, region, expected_points, stats):
	"""Monthly KPI points for the period, using SME KPI Settings."""
	staff_token = staff.get("user_id") or staff.get("employee_name") or staff.get("employee") or ""
	tokens = set(staff.get("match_values") or [])
	tokens.update(expand_staff_tokens(staff_token))
	if not staff_token and tokens:
		staff_token = next(iter(tokens))
	actuals = collect_actuals(from_date, to_date, staff_token, list(tokens)) if staff_token else {}
	score, _yearly, _lines = score_actuals(region, actuals)
	pct = (score / expected_points * 100) if expected_points else 0
	return flt(score, 2), pct, actuals


def _points_breakdown(actuals, region):
	"""Monthly rows earn actual × score points. Yearly rows stay out of the monthly score."""
	_score, _yearly, lines = score_actuals(region, actuals or {})
	return lines


def _sum_points_breakdown(rows):
	agg = {}
	for row in rows:
		for line in row.get("points_breakdown") or []:
			bucket = agg.setdefault(
				line["key"],
				{
					"key": line["key"],
					"label": line["label"],
					"metric": line["metric"],
					"actual": 0.0,
					"earned": 0.0,
					"points": None,
					"score_mode": line.get("score_mode"),
				},
			)
			bucket["actual"] = flt(bucket["actual"] + flt(line.get("actual") or 0), 2)
			bucket["earned"] = flt(bucket["earned"] + flt(line.get("earned") or 0), 2)
	return list(agg.values())
