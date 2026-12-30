# Copyright (c) 2026, TIF Customization and contributors
# License: MIT
"""SME period summary (copy page) — Marketing / Meetings / M&E / Training + Score."""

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
	staff_match_sql,
	visit_day_sql as _visit_day_sql,
)
from tif_customization.tif_customization.model_school import count_tif_departments
from tif_customization.tif_customization.field_visit_travel_cost import (
	DEFAULT_PER_KM_FUEL,
	aggregate_visit_expenses_by_staff,
	resolve_per_km_fuel,
)
from tif_customization.tif_customization.page.smes_target_base___k.smes_target_base_kpi_config import (
	REGION_KEYS,
	REGION_LABELS,
)
from tif_customization.tif_customization.page.sme_kpi_details.sme_kpi_details import (
	ONBOARDED_SCHOOL_SQL,
	_distinct_schools,
	_enriched_actuals,
)
from tif_customization.tif_customization.page.smes_target_base___k.smes_target_base___k import (
	_count_actuals,
	_fiscal_year_start,
)
from tif_customization.tif_customization.sme_kpi_policy import (
	averaged_rows,
	collect_actuals,
	outcome_achievement,
	outcome_targets,
	per_day_points,
	region_label,
	resolve_working_days,
	score_actuals,
	resolve_staff_days,
	with_yearly_actuals,
)
from tif_customization.tif_customization.sme_training_sessions import get_sme_onsite_sessions

SME_DESIGNATION = "School Marketing Executive"

# Hidden from SME Summary Report Copy table / cards (still Active elsewhere).
EXCLUDED_SME_EMPLOYEES = frozenset({"HR-EMP-00006"})  # Hafiz Shahnawaz Awan
EXCLUDED_SME_NAME_NEEDLES = ("hafiz shahnawaz",)

# Activity types that roll into the summary columns / visited days
# "Visits" is the current school-visit form; "Marketing" is the legacy type.
# Internal Meeting counts toward Visited Days (office / staff meeting day) but
# does not inflate Marketing / Meeting / M&E KPI columns below.
SUMMARY_TYPES = (
	"Marketing",
	"Visits",
	"Registration of New Schools",
	"Meeting",
	"Internal Meeting",
	"M&E",
	"Training",
	"Workshop",
	"Workshop Conducted",
	"Workshop Arranged",
	"Meeting with Ulama and Educationist",
	"Teachers Training Meeting",
	"Academic Task",
	"Academic / Other Official Tasks",
	"Other Official Tasks",
	"Headoffice/ Regional Office/ Out of Station Visit",
	"Co-curricular Activity",
	"Quiz Arranged",
)

# Activity (period) columns — aligned with SME KPI Details / Target Base KPI sheet
KPI_COLUMNS = (
	{"key": "workshop_arranged", "label": "Workshop Arranged", "metric": "workshop_arranged"},
	{"key": "workshop", "label": "Workshop Conducted through SME (Onsite)", "metric": "workshop_conducted"},
	{"key": "meeting_ulama", "label": "Meeting / Ulama and Educationist", "metric": "meeting_ulama"},
	{"key": "teachers_training_meeting", "label": "Teachers Training Meeting (Onsite School)", "metric": "teachers_training_meeting"},
	{
		"key": "headoffice_visit",
		"label": "Head Office / Regional Office / Out of Station Visit",
		"metric": "headoffice_visit",
	},
	{"key": "academic_task", "label": "Academic Task (Content Development)", "metric": "academic_task"},
	{"key": "other_official", "label": "Other Official Tasks", "metric": "other_official"},
)
KPI_KEYS = tuple(c["key"] for c in KPI_COLUMNS)

# Card / footer totals for these must be DISTINCT Field Visits (same as drilldown).
# Per-SME `_count_actuals` can credit one visit to more than one officer; summing
# those rows inflates the card (e.g. Teachers Training 25 vs details 23).
DISTINCT_VISIT_CARD_METRICS = (
	"meeting_ulama",
	"teachers_training_meeting",
	"headoffice_visit",
	"academic_task",
	"other_official",
)

OUTCOME_METRIC_KEYS = (
	"enrolment",
	"quiz",
	"co_curricular",
	"new_schools",
	"workshop_registration",
	"volunteers",
	"model_school_a",
	"model_school_b",
)
OUTCOME_KEYS = tuple(f"outcome_{key}" for key in OUTCOME_METRIC_KEYS) + ("outcome_pct",)


def _outcome_columns():
	return tuple(
		{
			"key": f"outcome_{cfg['key']}",
			"label": cfg["label"],
			"short_label": cfg.get("short_label") or cfg["label"],
			"metric": cfg["metric"],
			"yearly_min": cfg["target"],
		}
		for cfg in outcome_targets("karachi")
	)


def _summary_outcome_columns():
	"""New Registered + outcomes, with Model A / B / C as the split of new registered schools."""
	models = (
		{
			"key": "outcome_model_school_a",
			"label": _("Model A"),
			"short_label": _("Model A"),
			"metric": "model_school_a",
			"yearly_min": 0,
		},
		{
			"key": "outcome_model_school_b",
			"label": _("Model B"),
			"short_label": _("Model B"),
			"metric": "model_school_b",
			"yearly_min": 0,
		},
		{
			"key": "outcome_model_school_c",
			"label": _("Model C"),
			"short_label": _("Model C"),
			"metric": "model_school_c",
			"yearly_min": 0,
		},
	)
	online_participants_col = {
		"key": "outcome_online_participants",
		"label": _("Online Workshop Participants SME"),
		"short_label": _("Online Workshop Participants SME"),
		"metric": "online_participants",
		"yearly_min": 0,
	}
	out = []
	seen = set()
	for col in _outcome_columns():
		if col.get("metric") in ("model_school_a", "model_school_b"):
			continue
		item = dict(col)
		if item.get("metric") == "workshop_registration":
			item["label"] = _("Onsite Workshop Participants")
			item["short_label"] = _("Onsite Workshop Participants")
		if item.get("metric") == "enrolment":
			item["label"] = _("Enrollment of Participants in Online Course through SME")
			item["short_label"] = _("Enrollment of Participants in Online Course through SME")
		out.append(item)
		seen.add(item["key"])
		if item.get("metric") == "new_schools":
			for model in models:
				if model["key"] not in seen:
					out.append(dict(model))
					seen.add(model["key"])
		if item.get("metric") == "workshop_registration":
			if online_participants_col["key"] not in seen:
				out.append(dict(online_participants_col))
				seen.add(online_participants_col["key"])
	return out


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
	staff_q = (filters.get("staff") or filters.get("employee") or "").strip()
	if staff_q and staff_rows:
		exact = [
			s
			for s in staff_rows
			if staff_q in {s.get("employee"), s.get("key"), s.get("user_id")}
		]
		if exact:
			staff_rows = exact
		else:
			ql = staff_q.lower()
			staff_rows = [
				s
				for s in staff_rows
				if ql
				in " ".join(
					[
						str(s.get("key") or ""),
						str(s.get("employee") or ""),
						str(s.get("employee_name") or ""),
						str(s.get("user_id") or ""),
					]
				).lower()
			]
	if not staff_rows:
		return {
			"rows": [],
			"count": 0,
			"total": 0.0,
			"from_date": str(from_date),
			"to_date": str(to_date),
			"default_rate": DEFAULT_PER_KM_FUEL,
		}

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
					"names": [c.name],
					"employee": c.employee,
					"employee_name": c.employee_name or c.employee,
					"posting_date": str(c.posting_date) if c.posting_date else "",
					"amount": flt(amt, 2),
					"km": None,
					"km_on_docs": None,
					"km_source": "—",
					"rate": None,
					"travel_mode": "—",
					"computation": _("Expense Claim total claimed amount"),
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
					"names": fv.get("names") or ([fv.get("name")] if fv.get("name") else []),
					"employee": staff_key or "",
					"employee_name": fv.get("employee_name") or key_to_name.get(staff_key) or "",
					"posting_date": fv.get("posting_date") or "",
					"amount": flt(amt, 2),
					"km": fv.get("km"),
					"km_on_docs": fv.get("km_on_docs"),
					"km_source": fv.get("km_source") or "",
					"rate": fv.get("rate"),
					"travel_mode": fv.get("travel_mode") or "—",
					"computation": fv.get("computation") or "",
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
		"default_rate": DEFAULT_PER_KM_FUEL,
	}


@frappe.whitelist()
def get_report_data(filters=None):
	if not frappe.has_permission("Field Visit", "read"):
		frappe.throw(_("You are not permitted to view Field Visit data."))

	filters = _parse_filters(filters)
	from tif_customization.tif_customization.field_visit_permissions import visit_location_scope

	# Province / City must narrow every card and table column (KPI activities, points,
	# outcomes, school counts) — not only the SME list. Scope all visit-date queries.
	from tif_customization.tif_customization import sme_report_client

	if sme_report_client.is_outdated(filters):
		sme_report_client.prompt_refresh()
	with visit_location_scope(filters.get("province"), filters.get("city")):
		data = _get_report_data(filters)
	data["script_version"] = sme_report_client.script_version()
	return data


def _get_report_data(filters):
	from_date, to_date = _resolve_dates(filters)
	working_days = resolve_working_days(filters, from_date, to_date)
	region = (filters.get("region") or "karachi").strip().lower()
	if region not in REGION_KEYS:
		region = "karachi"

	supervisor = (filters.get("supervisor") or "").strip()
	employee_filter = (filters.get("employee") or filters.get("staff") or "").strip()
	supervisors = _list_field_supervisors()
	supervisor_stats = _supervisor_stats(supervisors)
	# When a supervisor is selected, team data is already scoped; show that one supervisor.
	if supervisor:
		matched = [
			s
			for s in supervisors
			if supervisor
			in {
				(s.get("value") or "").strip(),
				(s.get("name") or "").strip(),
				(s.get("field_officer") or "").strip(),
				(s.get("employee_name") or "").strip(),
				(s.get("label") or "").strip(),
				(s.get("employee") or "").strip(),
				(s.get("user_id") or "").strip(),
			}
		]
		if matched:
			supervisors = matched
		supervisor_stats = {
			**_supervisor_stats(supervisors if matched else supervisors),
			"total": 1,
			"filtered": True,
		}

	staff_rows = _get_sme_staff(filters)
	# Training sessions are filtered by their own location, so keep the full roster here.
	roster_rows = staff_rows
	# SME filter alone: Field Supervisors card must not stay org-wide (usually 3).
	# Show only supervisors that are the selected SME themselves (often 0).
	if employee_filter and not supervisor:
		emp_ids = {
			(s.get("employee") or "").strip()
			for s in staff_rows
			if (s.get("employee") or "").strip()
		}
		emp_names = {
			(s.get("employee_name") or "").strip().lower()
			for s in staff_rows
			if (s.get("employee_name") or "").strip()
		}
		matched_sv = [
			s
			for s in supervisors
			if (s.get("employee") or "").strip() in emp_ids
			or (s.get("employee_name") or "").strip().lower() in emp_names
			or (s.get("value") or "").strip() in emp_ids
			or (s.get("name") or "").strip() in emp_ids
		]
		supervisors = matched_sv
		supervisor_stats = {
			**_supervisor_stats(matched_sv),
			"total": len(matched_sv),
			"filtered": True,
		}

	province = (filters.get("province") or "").strip()
	city = (filters.get("city") or "").strip()
	_location_filtered = bool(province or city) and not supervisor and not employee_filter
	visit_stats = _load_visit_stats(
		from_date, to_date, staff_rows, city=city, province=province
	)
	if province or city:
		# Only SMEs with at least one visit in the selected province / city.
		active_keys = {
			key
			for key, st in visit_stats.items()
			if any(
				cint(st.get(k) or 0)
				for k in (
					"marketing",
					"followup",
					"new",
					"me",
					"meetings",
					"workshop_conducted",
					"workshop_arranged",
					"trainings",
				)
			)
		}
		staff_rows = [s for s in staff_rows if s.get("key") in active_keys]
	if _location_filtered:
		emp_in_view = {(s.get("employee") or "").strip() for s in staff_rows if s.get("employee")}
		matched_sv = [
			sv
			for sv in supervisors
			if _supervisor_subordinate_ids(sv.get("value") or sv.get("user_id") or sv.get("name") or "")
			& emp_in_view
		]
		supervisors = matched_sv
		supervisor_stats = {**_supervisor_stats(matched_sv), "total": len(matched_sv), "filtered": True}
	expenses = _load_expenses(from_date, to_date, staff_rows)
	present_days_map = _present_days_by_employee(
		from_date, to_date, [s.get("employee") for s in staff_rows]
	)

	fy_start_year = cint(_fiscal_year_start(to_date.year, to_date.month))
	ytd_from = getdate(f"{fy_start_year}-07-01")
	if ytd_from > to_date:
		ytd_from = from_date

	expected_points_by_region = {
		rk: working_days * per_day_points(rk) for rk in REGION_KEYS
	}
	default_expected = expected_points_by_region.get(region) or expected_points_by_region["karachi"]
	rows = []
	totals = defaultdict(float)
	mk_schools_all, me_schools_all = set(), set()

	for staff in staff_rows:
		key = staff["key"]
		stats = visit_stats.get(key) or {}
		mk_schools = stats.get("_mk_schools") or set()
		me_schools = stats.get("_me_schools") or set()
		mk_schools_all |= mk_schools
		me_schools_all |= me_schools
		followup = cint(stats.get("followup") or 0)
		new = cint(stats.get("new") or 0)
		marketing = cint(stats.get("marketing") or 0)
		marketing_new = cint(stats.get("marketing_new") or 0)
		model_a = cint(stats.get("model_a") or 0)
		model_b = cint(stats.get("model_b") or 0)
		model_c = cint(stats.get("model_c") or 0)
		meetings = cint(stats.get("meetings") or 0)
		active = cint(stats.get("active") or 0)
		inactive = cint(stats.get("inactive") or 0)
		me = cint(stats.get("me") or 0)
		schools = cint(stats.get("schools") or 0)
		participants = cint(stats.get("participants") or 0)
		visited_days = cint(stats.get("visited_days") or 0)
		present_days = flt(present_days_map.get(staff.get("employee")) or 0, 1)
		# Province / City / Area come only from Field Officer master (not visit data).
		# Do not overwrite filter province/city — those are used for scoped card totals.
		fo_province = _clean_location(staff.get("fo_province"))
		fo_city = _clean_location(staff.get("fo_city"))
		area = _clean_location(staff.get("fo_area"))
		# Category New on a Marketing visit is in both cards. Count that visit once here.
		grand_total = followup + new + marketing + meetings + me - marketing_new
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
			"region_label": region_label(staff_region) or REGION_LABELS.get(staff_region, staff_region),
			"province": fo_province,
			"city": fo_city,
			"area": area,
			"user_id": staff.get("user_id"),
			"employment_type": (staff.get("employment_type") or "").strip(),
			"label": _sme_display_label(staff),
			"followup": followup,
			"new": new,
			"marketing": marketing,
			"marketing_new": marketing_new,
			"number_of_school": len(mk_schools) + len(me_schools),
			"model_a": model_a,
			"model_b": model_b,
			"model_c": model_c,
			"meetings": meetings,
			"active": active,
			"inactive": inactive,
			"me": me,
			"schools": schools,
			"participants": participants,
			"grand_total": grand_total,
			"expenses": expense_amt,
			"visited_days": visited_days,
			"present_days": present_days,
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
			if col["key"] == "workshop":
				# Card / table: Field Visit type = Workshop Conducted or Workshop.
				row["workshop"] = cint(stats.get("workshop_conducted") or 0)
			elif col["key"] == "workshop_arranged":
				row["workshop_arranged"] = cint(stats.get("workshop_arranged") or 0)
			else:
				row[col["key"]] = cint(actuals.get(col["key"]) or 0)
		ytd_actuals = {}
		row.update(_outcome_row_fields(staff, ytd_from, to_date, staff_region, yearly_actuals=ytd_actuals))
		row["points_breakdown"] = _points_breakdown(
			with_yearly_actuals(actuals, ytd_actuals, staff_region), staff_region
		)
		row["activity_pct"] = flt(score_pct, 2)
		# Visit From→To new active registered schools (services running).
		period_tokens = list(
			{
				*(staff.get("match_values") or []),
				*(
					expand_staff_tokens(
						(staff.get("user_id") or staff.get("employee_name") or staff.get("employee") or "").strip()
					)
					if (staff.get("user_id") or staff.get("employee_name") or staff.get("employee"))
					else []
				),
				*(expand_staff_tokens(staff["employee"]) if staff.get("employee") else []),
			}
		)
		period_tokens = [str(t).strip() for t in period_tokens if t]
		row["outcome_new_schools_period"] = (
			cint(_distinct_schools(from_date, to_date, period_tokens, ONBOARDED_SCHOOL_SQL))
			if period_tokens
			else 0
		)
		rows.append(row)
		for k in (
			"followup",
			"new",
			"marketing",
			"marketing_new",
			"model_a",
			"model_b",
			"model_c",
			"meetings",
			"active",
			"inactive",
			"me",
			"schools",
			"participants",
			"grand_total",
			"expenses",
			"visited_days",
			"present_days",
			"difference",
			"total_points",
			"earned_points",
			"score",
			"score_points",
			*KPI_KEYS,
			*OUTCOME_KEYS,
		):
			if k == "outcome_pct":
				continue
			totals[k] += flt(row.get(k) or 0)

	rows.sort(key=lambda r: (-flt(r.get("percentage") or 0), (r.get("employee_name") or "").lower()))

	outcome_pcts = [flt(r.get("outcome_pct") or 0) for r in averaged_rows(rows) if r.get("outcome_pct") is not None]

	money_or_points = ("expenses", "score_points", "total_points", "earned_points", "present_days")
	totals_out = {
		k: (flt(v, 2) if k in money_or_points else cint(v))
		for k, v in totals.items()
		if k not in ("score",)
	}
	# Footer Activity % = earned ÷ expected.
	totals_out["activity_pct"] = flt(
		(totals.get("earned_points", 0) / totals.get("total_points", 0) * 100)
		if totals.get("total_points")
		else 0,
		2,
	)
	if len(rows) == 1:
		working_days = rows[0]["working_days"]
	totals_out["percentage"] = totals_out["activity_pct"]
	totals_out["score"] = totals_out["percentage"]
	totals_out["points_breakdown"] = _sum_points_breakdown(rows)
	totals_out["working_days"] = working_days
	visited_days_max = max((cint(r.get("visited_days") or 0) for r in rows), default=0)
	totals_out["visited_days"] = visited_days_max
	totals_out["outcome_pct"] = flt(
		sum(outcome_pcts) / len(outcome_pcts) if outcome_pcts else 0,
		2,
	)
	expense_total = flt(sum(flt(r.get("expenses") or 0) for r in rows), 2)
	totals_out["expenses"] = expense_total

	# Align Activity card / footer totals with drilldown (distinct visits).
	filter_province = (filters.get("province") or "").strip()
	filter_city = (filters.get("city") or "").strip()
	for key, n in _distinct_visit_metric_counts(
		from_date,
		to_date,
		staff_rows,
		DISTINCT_VISIT_CARD_METRICS,
		city=filter_city,
		province=filter_province,
	).items():
		totals[key] = n
		totals_out[key] = n

	period_outcome = _report_outcome_fy_totals(staff_rows, ytd_from, to_date)
	# Distinct new schools strictly inside Visit From → Visit To (Overview card).
	period_filter_outcome = _report_outcome_fy_totals(staff_rows, from_date, to_date)
	period_new_schools = cint((period_filter_outcome.get("new_schools") or {}).get("actual") or 0)
	# Table footer is 1 July (current fiscal year) through the selected Visit To date.
	for cfg in outcome_targets("karachi"):
		okey = f"outcome_{cfg['key']}"
		if cfg["key"] in period_outcome:
			totals_out[okey] = period_outcome[cfg["key"]]["actual"]
	# Model C is the rest of the new registered schools. The footer is that distinct total,
	# not the sum of each officer's column.
	totals_out["outcome_model_school_c"] = cint(
		(period_outcome.get("model_school_c") or {}).get("actual") or 0
	)
	totals_out["outcome_online_participants"] = cint(
		(period_outcome.get("online_participants") or {}).get("actual") or 0
	)

	# Outcome cards: 1 July of the current fiscal year through today.
	report_day = getdate(today())
	fy_card_year = cint(_fiscal_year_start(report_day.year, report_day.month))
	outcome_fy_from = getdate(f"{fy_card_year}-07-01")
	outcome_fy_to = report_day
	if outcome_fy_from > outcome_fy_to:
		outcome_fy_from = outcome_fy_to
	outcome_fy = _report_outcome_fy_totals(staff_rows, outcome_fy_from, outcome_fy_to)
	# Workshop card: onsite SME sessions from the Teacher Training Dashboard source.
	workshop_sessions = get_sme_onsite_sessions(
		roster_rows, outcome_fy_from, outcome_fy_to, province=filter_province, city=filter_city
	)
	outcome_fy["workshop_conducted"] = {
		"actual": len(workshop_sessions),
		"yearly_min": 0,
		"metric": "workshop_conducted",
		"label": _("Workshop"),
		"sessions": workshop_sessions,
	}
	# Onsite Workshop Participants card: participants of those same sessions.
	outcome_fy.setdefault(
		"workshop_registration",
		{"yearly_min": 0, "metric": "workshop_registration", "label": _("Onsite Workshop Participants")},
	)["actual"] = sum(s["participants"] for s in workshop_sessions)
	outcome_fy_label = f"{outcome_fy_from.strftime('%d-%b-%Y')} → {outcome_fy_to.strftime('%d-%b-%Y')}"
	# Outcomes card = full FY (1 July→today). Overview card uses kpis.new_schools_period (Visit From→To).
	fy_new_schools = dict(outcome_fy.get("new_schools") or {})
	outcome_fy["new_schools_ytd"] = fy_new_schools
	outcome_fy["new_schools"] = {
		**(fy_new_schools or {}),
		"scope": "fiscal_ytd",
	}
	# Staff token for province / monthly school cards — must honour SME filter.
	# Pass a single Employee id; expand_staff_tokens resolves user/name variants.
	# (Do not comma-join — expand_staff_tokens treats the whole string as one value.)
	staff_scope = ""
	if employee_filter:
		staff_scope = (
			(staff_rows[0].get("employee") if staff_rows else "")
			or employee_filter
		).strip()

	# Total Schools card must match province drill-down (Active + Active New + Model 0).
	try:
		from tif_customization.tif_customization.api.field_visit_drilldown import (
			get_total_schools_by_province,
		)

		prov = get_total_schools_by_province(
			{
				"from_date": str(outcome_fy_from),
				"to_date": str(outcome_fy_to),
				"staff": staff_scope,
				"supervisor": "" if staff_scope else (supervisor or ""),
				"sme_roster": 0 if (staff_scope or supervisor) else 1,
				"province": filter_province or "",
				"city": filter_city or "",
				"submitted_only": 1,
			}
		)
		prov_totals = prov.get("totals") or {}
		# Cards + province dialog must share the same disjoint buckets:
		# Active / Active New / Model 0 (a school in Active is not also Model 0).
		outcome_fy["total_schools"] = {
			"actual": cint(prov_totals.get("total") or 0),
			"yearly_min": 0,
			"metric": "total_schools",
			"label": _("Total Schools"),
		}
		# Active Schools = Active + Active New (programs running)
		outcome_fy["active_schools"] = {
			"actual": cint(prov_totals.get("active") or 0)
			+ cint(prov_totals.get("active_new") or 0),
			"yearly_min": 0,
			"metric": "active_schools",
			"label": _("Active Schools"),
		}
		outcome_fy["model_school_0"] = {
			"actual": cint(prov_totals.get("model_0") or 0),
			"yearly_min": 0,
			"metric": "model_school_0",
			"label": _("Model 0 (No Program Selected)"),
		}
	except Exception:
		frappe.log_error(frappe.get_traceback(), "SME Total Schools Align Error")

	# Model A + B + C = Number of School (follow-up visits + new school visits).
	model_counts = {"model_a": 0, "model_b": 0, "model_c": 0}
	for staff in staff_rows:
		stats = visit_stats.get(staff["key"]) or {}
		for key in model_counts:
			model_counts[key] += cint(stats.get(key) or 0)

	schools_monthly = {"rows": [], "totals": {}}
	try:
		from tif_customization.tif_customization.api.field_visit_drilldown import (
			get_schools_monthly_breakup,
		)

		# Month cards follow the selected Visit From → Visit To range (not the fiscal year).
		schools_monthly = get_schools_monthly_breakup(
			{
				"from_date": str(from_date),
				"to_date": str(to_date),
				"staff": staff_scope,
				"supervisor": "" if staff_scope else (supervisor or ""),
				"province": filter_province or "",
				"city": filter_city or "",
				"submitted_only": 1,
			}
		) or schools_monthly
	except Exception:
		frappe.log_error(frappe.get_traceback(), "SME Schools Monthly Breakup Error")

	return {
		"from_date": str(from_date),
		"to_date": str(to_date),
		"ytd_from": str(ytd_from),
		"outcome_fy_from": str(outcome_fy_from),
		"outcome_fy_to": str(outcome_fy_to),
		"outcome_fy_label": outcome_fy_label,
		"fiscal_year_label": f"{fy_start_year}-{str(fy_start_year + 1)[-2:]}",
		"working_days": working_days,
		"supervisor": supervisor,
		"supervisor_label": _supervisor_label(supervisor) if supervisor else "",
		"supervisors": supervisors,
		"supervisor_stats": supervisor_stats,
		"region": region,
		"region_label": region_label(region) or REGION_LABELS.get(region, region),
		"expected_points": flt(default_expected, 2),
		"points_guide": [
			{
				"key": rk,
				"label": region_label(rk) or REGION_LABELS[rk],
				"per_day": per_day_points(rk),
			}
			for rk in REGION_KEYS
		],
		"rows": rows,
		"totals": totals_out,
		"outcome_fy": outcome_fy,
		"schools_monthly": schools_monthly,
		"kpi_columns": list(KPI_COLUMNS),
		"outcome_columns": _summary_outcome_columns(),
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
			"workshop_arranged": cint(totals.get("workshop_arranged") or 0),
			"workshop": cint(totals.get("workshop") or 0),
			"meeting_ulama": cint(totals.get("meeting_ulama") or 0),
			"teachers_training_meeting": cint(totals.get("teachers_training_meeting") or 0),
			"headoffice_visit": cint(totals.get("headoffice_visit") or 0),
			"academic_task": cint(totals.get("academic_task") or 0),
			"other_official": cint(totals.get("other_official") or 0),
			"quiz": cint(totals.get("quiz") or 0) or cint(totals.get("outcome_quiz") or 0),
			"co_curricular": cint(totals.get("co_curricular") or 0),
			"marketing": cint(totals.get("marketing") or 0),
			"marketing_new": cint(totals.get("marketing_new") or 0),
			# Number of School = unique schools in marketing visits + unique schools in M&E visits.
			"number_of_school": len(mk_schools_all) + len(me_schools_all),
			"unique_marketing_schools": len(mk_schools_all),
			"unique_me_schools": len(me_schools_all),
			"me": cint(totals.get("me") or 0),
			"training": cint(totals.get("workshop") or 0),
			# Same as Overview card / SME Summary dialog: Marketing + Follow up + M&E
			"school_visits": cint(totals.get("marketing") or 0)
			+ cint(totals.get("followup") or 0)
			+ cint(totals.get("me") or 0),
			"total_points": flt(totals.get("total_points") or 0, 2),
			"earned_points": flt(totals.get("earned_points") or 0, 2),
			"percentage": totals_out["percentage"],
			"sme_count": len(rows),
			"supervisor_count": cint(supervisor_stats.get("total") or 0),
			"sme_supervisor_count": cint(supervisor_stats.get("sme_supervisors") or 0),
			"model_a": cint(model_counts.get("model_a") or 0),
			"model_b": cint(model_counts.get("model_b") or 0),
			"model_c": cint(model_counts.get("model_c") or 0),
			"model_school_a": cint(totals_out.get("outcome_model_school_a") or 0),
			"model_school_b": cint(totals_out.get("outcome_model_school_b") or 0),
			# Distinct new active registered schools (FY YTD Jul→to_date).
			"new_schools": cint(totals_out.get("outcome_new_schools") or 0),
			# Distinct new active registered schools inside Visit From → Visit To only.
			"new_schools_period": period_new_schools,
		},
		"regions": [{"key": rk, "label": REGION_LABELS[rk]} for rk in REGION_KEYS],
	}


def _staff_token_list(staff_rows):
	tokens = set()
	for staff in staff_rows or []:
		staff_token = (
			staff.get("user_id") or staff.get("employee_name") or staff.get("employee") or ""
		).strip()
		for v in staff.get("match_values") or []:
			if v:
				tokens.add(str(v).strip())
		if staff_token:
			tokens.update(expand_staff_tokens(staff_token))
		if staff.get("employee"):
			tokens.update(expand_staff_tokens(staff["employee"]))
	return list(tokens)


def _distinct_visit_metric_counts(
	from_date, to_date, staff_rows, metrics, city=None, province=None
):
	"""COUNT(DISTINCT fv.name) per metric — same filters as visit drilldown + sme_roster."""
	from tif_customization.tif_customization.api.field_visit_drilldown import _metric_condition
	from tif_customization.tif_customization.sme_kpi_attribution import kpi_staff_match_sql

	out = {m: 0 for m in metrics}
	if not staff_rows or not metrics:
		return out

	tokens = _staff_token_list(staff_rows)
	if not tokens:
		return out

	visit_day = _visit_day_sql("fv")
	params = {
		"from_date": from_date,
		"to_date": to_date,
		"staff_tokens": tuple(t.lower() for t in tokens) or ("__none__",),
	}
	base = [
		"fv.docstatus = 1",
		f"{visit_day} BETWEEN %(from_date)s AND %(to_date)s",
		kpi_staff_match_sql(tokens, "fv", "staff_tokens"),
	]
	province = (province or "").strip()
	city = (city or "").strip()
	if province:
		base.append(
			"""COALESCE(
				NULLIF(TRIM(fv.province), ''),
				NULLIF(TRIM(fv.me_province), ''),
				NULLIF(TRIM(fv.training_province), '')
			) = %(province)s"""
		)
		params["province"] = province
	if city:
		base.append(
			"""COALESCE(
				NULLIF(TRIM(fv.city), ''),
				NULLIF(TRIM(fv.me_city), ''),
				NULLIF(TRIM(fv.training_city), ''),
				NULLIF(TRIM(fv.mt_city), '')
			) = %(city)s"""
		)
		params["city"] = city

	for metric in metrics:
		conds = list(base) + [_metric_condition(metric, "fv")]
		where_sql = " AND ".join(f"({c})" for c in conds)
		out[metric] = cint(
			frappe.db.sql(
				f"SELECT COUNT(*) FROM `tabField Visit` fv WHERE {where_sql}",
				params,
			)[0][0]
			or 0
		)
	return out


def _report_outcome_fy_totals(staff_rows, ytd_from, to_date):
	"""Single FY YTD outcome totals for all SMEs in the report (current fiscal year → to_date)."""
	token_list = _staff_token_list(staff_rows)
	actuals = (
		_enriched_actuals(ytd_from, to_date, "", token_list)
		if token_list
		else {}
	)
	out = {}
	for cfg in outcome_targets("karachi"):
		key = cfg["key"]
		actual = flt(actuals.get(key, 0))
		out[key] = {
			"actual": flt(actual, 2) if key == "workshop_registration" else cint(actual),
			"yearly_min": cint(cfg.get("target") or 0),
			"metric": cfg.get("metric") or key,
			"label": cfg.get("label") or key,
		}
	out["model_school_c"] = {
		"actual": cint(actuals.get("model_school_c") or 0),
		"yearly_min": 0,
		"metric": "model_school_c",
		"label": _("Model C"),
	}
	for key, label in (
		("active_schools", _("Active Schools")),
		("inactive_schools", _("Inactive Schools")),
		("model_school_0", _("Model 0 (No Program Selected)")),
		("total_schools", _("Total Schools")),
		("online_workshop", _("Online Workshop")),
		("online_participants", _("Online Participants")),
	):
		out[key] = {
			"actual": cint(actuals.get(key) or 0),
			"yearly_min": 0,
			"metric": key,
			"label": label,
		}
	return out


def _outcome_row_fields(staff, ytd_from, to_date, region="karachi", yearly_actuals=None):
	staff_token = (staff.get("user_id") or staff.get("employee_name") or staff.get("employee") or "").strip()
	tokens = set(staff.get("match_values") or [])
	if staff_token:
		tokens.update(expand_staff_tokens(staff_token))
	if staff.get("employee"):
		tokens.update(expand_staff_tokens(staff["employee"]))
	tokens = list(tokens)
	ytd = (
		_enriched_actuals(ytd_from, to_date, staff_token, tokens)
		if (staff_token or tokens)
		else {}
	)
	fields = {}
	pcts = []
	for cfg in outcome_targets(region or "karachi"):
		key = cfg["key"]
		actual = flt(ytd.get(key, 0))
		target = flt(cfg["target"])
		pct = outcome_achievement(actual, target)
		fields[f"outcome_{key}"] = flt(actual, 2) if key == "workshop_registration" else cint(actual)
		fields[f"outcome_{key}_pct"] = flt(pct, 2)
		fields[f"outcome_{key}_target"] = target
		if target:
			pcts.append(pct)
	fields["outcome_model_school_c"] = cint(ytd.get("model_school_c") or 0)
	fields["outcome_model_school_0"] = cint(ytd.get("model_school_0") or 0)
	# Online workshop participants (training_mode Online) — same source as KPI card.
	fields["outcome_online_participants"] = cint(ytd.get("online_participants") or 0)
	fields["outcome_pct"] = flt(sum(pcts) / len(pcts), 2) if pcts else 0.0
	if yearly_actuals is not None:
		yearly_actuals.update(ytd)
	return fields


@frappe.whitelist()
def get_followup_schools_by_officer(filters=None):
	"""New + follow-up school visits grouped by field officer, for Number of School."""
	if not frappe.has_permission("Field Visit", "read"):
		frappe.throw(_("You are not permitted to view Field Visit data."))

	filters = _parse_filters(filters)
	from_date, to_date = _resolve_dates(filters)
	staff_rows = _get_sme_staff(filters)
	index = _staff_key_index(staff_rows)
	key_to_staff = {s["key"]: s for s in staff_rows}

	from tif_customization.tif_customization.api.field_visit_drilldown import (
		VISIT_REMARKS_EXTRA_SELECT,
		_school_sql,
		_visit_remarks,
	)
	from tif_customization.tif_customization.field_visit_permissions import apply_team_scope_to_conditions

	visit_day = _visit_day_sql("fv")
	conditions = [
		"fv.docstatus = 1",
		f"{visit_day} BETWEEN %(from_date)s AND %(to_date)s",
		# Matches Number of School card: all marketing visits + M&E visits.
		"fv.type IN ('Marketing', 'Visits', 'Registration of New Schools', 'M&E')",
	]
	params = {"from_date": from_date, "to_date": to_date}
	province = (filters.get("province") or "").strip()
	city = (filters.get("city") or "").strip()
	if province:
		conditions.append(f"({_province_sql('fv')}) = %(province)s")
		params["province"] = province
	if city:
		conditions.append(f"({_city_sql('fv')}) = %(city)s")
		params["city"] = city
	apply_team_scope_to_conditions(conditions, params, alias="fv")
	where_sql = " AND ".join(f"({c})" for c in conditions)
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
			fv.mt_remarks,
			fv.ot_remarks,
			fv.school_remarks_follow_up,
			fv.school_additional_remarks,
			fv.travel_remarks,
			fv.ot_academic_task_other,
			fv.ot_other_official_task_detail,
			{VISIT_REMARKS_EXTRA_SELECT},
			{visit_day} AS visit_date,
			{_school_sql("fv")} AS school,
			COALESCE(
				NULLIF(TRIM(fv.province), ''),
				NULLIF(TRIM(fv.me_province), ''),
				NULLIF(TRIM(fv.training_province), '')
			) AS province,
			COALESCE(NULLIF(TRIM(fv.area), ''), NULLIF(TRIM(fv.me_area), '')) AS area
		FROM `tabField Visit` fv
		WHERE {where_sql}
		ORDER BY visit_date DESC, fv.name DESC
		""",
		params,
		as_dict=True,
	)

	by_officer = {}
	name_counts = {}
	mk_all, me_all = set(), set()
	for row in rows:
		staff_key = _resolve_staff_key(row, index)
		if not staff_key:
			continue
		school = (row.get("school") or "").strip()
		norm = " ".join(school.lower().split())
		kind = "me" if row.get("type") == "M&E" else "marketing"
		if norm:
			name_counts[norm] = name_counts.get(norm, 0) + 1
			(me_all if kind == "me" else mk_all).add(norm)
		bucket = by_officer.setdefault(staff_key, {})
		school_key = f"{kind}::{norm or '__blank__'}"
		school_bucket = bucket.setdefault(
			school_key,
			{
				"school": school,
				"kind": kind,
				"province": (row.get("province") or "").strip(),
				"area": (row.get("area") or "").strip(),
				"visits": [],
			},
		)
		school_bucket["visits"].append(
			{
				"name": row.name,
				"visit_date": str(row.visit_date) if row.visit_date else "",
				"url": f"/field-visit-easy?name={row.name}",
				"province": (row.get("province") or "").strip(),
				"area": (row.get("area") or "").strip(),
				"remarks": _visit_remarks(row),
			}
		)

	officers = []
	for key, schools in by_officer.items():
		staff = key_to_staff.get(key) or {}
		school_rows = []
		for school_key, school in schools.items():
			norm = school_key.split("::", 1)[1]
			norm = "" if norm == "__blank__" else norm
			school_rows.append(
				{
					"school": school["school"] or _("No school name"),
					"kind": school["kind"],
					"blank": 0 if norm else 1,
					"province": school["province"],
					"area": school["area"],
					"visit_count": len(school["visits"]),
					"duplicate": 1 if norm and name_counts.get(norm, 0) > 1 else 0,
					"visits": school["visits"],
				}
			)
		school_rows.sort(key=lambda s: (-s["duplicate"], -s["visit_count"], (s["school"] or "").lower()))
		name = staff.get("employee_name") or key
		officers.append(
			{
				"key": key,
				"employee_name": name,
				"employment_type": (staff.get("employment_type") or "").strip(),
				"label": _sme_display_label(staff),
				"marketing_schools": sum(1 for s in school_rows if s["kind"] == "marketing" and not s["blank"]),
				"me_schools": sum(1 for s in school_rows if s["kind"] == "me" and not s["blank"]),
				"school_count": sum(1 for s in school_rows if not s["blank"]),
				"visit_count": sum(s["visit_count"] for s in school_rows),
				"schools": school_rows,
			}
		)
	officers.sort(key=lambda o: (-o["school_count"], -o["visit_count"], (o["employee_name"] or "").lower()))
	return {
		"from_date": str(from_date),
		"to_date": str(to_date),
		"officers": officers,
		"visit_count": sum(o["visit_count"] for o in officers),
		"unique_marketing_schools": len(mk_all),
		"unique_me_schools": len(me_all),
		"number_of_school": len(mk_all) + len(me_all),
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
	emp_fields = [
		"name",
		"employee_name",
		"user_id",
		"department",
		"employment_type",
		"status",
	]
	rows = frappe.get_all(
		"Employee",
		filters={"status": "Active", "designation": SME_DESIGNATION},
		fields=[f for f in emp_fields if f != "status"],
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
						"employment_type": "",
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

	rows = [
		r
		for r in rows
		if r.name not in EXCLUDED_SME_EMPLOYEES
		and not any(
			needle in (r.employee_name or "").lower() for needle in EXCLUDED_SME_NAME_NEEDLES
		)
	]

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
				"employment_type": (r.get("employment_type") or "").strip(),
				"division": fo.get("division") or "",
				"fo_city": fo.get("city") or "",
				"fo_area": fo.get("area") or "",
				"fo_province": fo.get("province") or "",
				"match_values": match_values,
			}
		)
	return result


def _present_days_by_employee(from_date, to_date, employee_ids):
	"""Present days in the report range — same rule as Individual Attendance Sheet.

	A day counts when there is check-in and check-out, and the day is not absent.
	(Matches attendance_sheet.get_individual_attendance_sheet_html.)
	"""
	ids = [e for e in (employee_ids or []) if e]
	if not ids or not frappe.db.table_exists("Employee Attendance Table"):
		return {}
	rows = frappe.db.sql(
		"""
		SELECT ea.employee AS employee,
			SUM(
				CASE
					WHEN IFNULL(t.absent, 0) <> 1
						AND t.check_in_1 IS NOT NULL
						AND TIME(t.check_in_1) <> '00:00:00'
						AND t.check_out_1 IS NOT NULL
						AND TIME(t.check_out_1) <> '00:00:00'
					THEN 1
					ELSE 0
				END
			) AS present_days
		FROM `tabEmployee Attendance Table` t
		INNER JOIN `tabEmployee Attendance` ea ON ea.name = t.parent
		WHERE t.date BETWEEN %(from_date)s AND %(to_date)s
			AND ea.employee IN %(employees)s
			AND IFNULL(ea.docstatus, 0) < 2
		GROUP BY ea.employee
		""",
		{"from_date": from_date, "to_date": to_date, "employees": tuple(ids)},
		as_dict=True,
	)
	return {r.employee: flt(r.present_days, 1) for r in rows}


def _clean_location(value) -> str:
	"""Drop placeholder / junk location labels (e.g. literal 'city')."""
	text = (value or "").strip()
	if not text:
		return ""
	if text.lower() in ("city", "area", "province", "-", "—", "n/a", "na", "none", "null"):
		return ""
	return text


def _sme_display_label(staff) -> str:
	"""SME display name only (employment type is a separate column)."""
	name = (
		(staff or {}).get("employee_name")
		or (staff or {}).get("user_id")
		or (staff or {}).get("employee")
		or ""
	).strip()
	return f"SME - {name}" if name else "SME"


def _field_officer_map(employees, user_ids):
	"""Map employee/user → Field Officer division + location fields."""
	out = {}
	if not frappe.db.exists("DocType", "Field Officer"):
		return out
	filters = {"status": "Active"}
	meta = frappe.get_meta("Field Officer")
	fields = ["name", "name1", "employee", "user", "division"]
	for f in ("city", "area", "province"):
		if meta.has_field(f):
			fields.append(f)
	rows = frappe.get_all(
		"Field Officer",
		filters=filters,
		fields=fields,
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
			"city": _clean_location(r.get("city")),
			"area": _clean_location(r.get("area")),
			"province": _clean_location(r.get("province")),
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


def _province_sql(alias="fv"):
	a = alias
	return f"""COALESCE(
		NULLIF(TRIM({a}.province), ''),
		NULLIF(TRIM({a}.me_province), ''),
		NULLIF(TRIM({a}.training_province), '')
	)"""


def _city_sql(alias="fv"):
	a = alias
	return f"""COALESCE(
		NULLIF(TRIM({a}.city), ''),
		NULLIF(TRIM({a}.me_city), ''),
		NULLIF(TRIM({a}.training_city), ''),
		NULLIF(TRIM({a}.mt_city), '')
	)"""


def _load_visit_stats(from_date, to_date, staff_rows, city=None, province=None):
	"""Aggregate Field Visit counts per SME key."""
	if not staff_rows:
		return {}

	index = {}
	for s in staff_rows:
		for v in s["match_values"]:
			index[str(v).strip().lower()] = s["key"]

	visit_day = _visit_day_sql("fv")
	city = (city or "").strip()
	province = (province or "").strip()
	extra_sql = ""
	params = {"from_date": from_date, "to_date": to_date, "types": SUMMARY_TYPES}
	if province:
		extra_sql += f" AND ({_province_sql('fv')}) = %(province)s"
		params["province"] = province
	if city:
		extra_sql += f" AND ({_city_sql('fv')}) = %(city)s"
		params["city"] = city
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
			fv.me_mqh_book_status,
			fv.school_name,
			fv.pending_school_name,
			fv.me_school_name,
			fv.qps_affiliated,
			fv.tps_affiliated,
			fv.cee_affiliated,
			COALESCE(fv.training_no_of_schools_attended, 0) AS schools,
			COALESCE(fv.training_no_of_participants, 0) AS participants,
			COALESCE(
				NULLIF(TRIM(fv.province), ''),
				NULLIF(TRIM(fv.me_province), ''),
				NULLIF(TRIM(fv.training_province), '')
			) AS province,
			({_city_sql("fv")}) AS city,
			COALESCE(
				NULLIF(TRIM(fv.area), ''),
				NULLIF(TRIM(fv.me_area), '')
			) AS area,
			{visit_day} AS visit_day
		FROM `tabField Visit` fv
		WHERE fv.docstatus = 1
		AND fv.type IN %(types)s
		AND {visit_day} IS NOT NULL
		AND {visit_day} BETWEEN %(from_date)s AND %(to_date)s
		{extra_sql}
		""",
		params,
		as_dict=True,
	)

	stats = {
		s["key"]: {
			"followup": 0,
			"new": 0,
			"marketing": 0,
			"marketing_new": 0,
			"meetings": 0,
			"active": 0,
			"inactive": 0,
			"me": 0,
			"model_a": 0,
			"model_b": 0,
			"model_c": 0,
			"schools": 0,
			"participants": 0,
			"trainings": 0,
			"workshop_conducted": 0,
			"workshop_arranged": 0,
			"province": "",
			"city": "",
			"area": "",
			"_days": set(),
			"_mk_schools": set(),
			"_me_schools": set(),
			"_province_counts": {},
			"_city_counts": {},
			"_area_counts": {},
		}
		for s in staff_rows
	}

	for row in rows:
		matched_keys = _resolve_staff_keys(row, index)
		if not matched_keys:
			continue
		# Activity KPI columns stay on the primary match (trainer-first for workshops).
		staff_key = matched_keys[0]
		bucket = stats[staff_key]
		vtype = row.get("type") or ""

		# New school visits are filed as type Visits, category New (type Marketing is rarely used).
		# Marketing Visit counts that same set, so the two cards match.
		# Follow up is Visits that are not category New.
		number_of_school = False
		if vtype in ("Marketing", "Visits", "Registration of New Schools"):
			cat = (row.get("marketing_visit_category") or "").strip()
			is_new = vtype == "Registration of New Schools" or cat == "New"
			if is_new or vtype == "Marketing":
				bucket["marketing"] += 1
			if is_new:
				bucket["new"] += 1
				bucket["marketing_new"] += 1
				number_of_school = True
			elif vtype != "Marketing":
				bucket["followup"] += 1
				number_of_school = True
		elif vtype in ("Meeting", "Meeting with Ulama and Educationist"):
			bucket["meetings"] += 1
		elif vtype == "M&E":
			bucket["me"] += 1
			status = _effective_me_status(row.get("me_activity_status"), row.get("me_mqh_book_status"))
			if status == "active":
				bucket["active"] += 1
			elif status == "inactive":
				bucket["inactive"] += 1
		if number_of_school:
			# Model A = 3 departments, Model B = 2, Model C = 1 or none.
			dept_n = count_tif_departments(row)
			if dept_n >= 3:
				bucket["model_a"] += 1
			elif dept_n == 2:
				bucket["model_b"] += 1
			else:
				bucket["model_c"] += 1
		# Number of School: unique schools in marketing visits (any category) + unique schools in M&E.
		# School can sit in any of these fields depending on how the visit was filed
		# (same order as the Number of School drill-down).
		if vtype in ("Marketing", "Visits", "Registration of New Schools", "M&E"):
			school_key = _norm_school(
				row.get("school_name") or row.get("pending_school_name") or row.get("me_school_name")
			)
			if school_key:
				bucket["_me_schools" if vtype == "M&E" else "_mk_schools"].add(school_key)
		if vtype in ("Training", "Workshop", "Workshop Conducted", "Workshop Arranged", "Teachers Training Meeting"):
			bucket["schools"] += cint(row.get("schools") or 0)
			bucket["participants"] += cint(row.get("participants") or 0)
			bucket["trainings"] += 1
			if vtype in ("Workshop Conducted", "Workshop"):
				bucket["workshop_conducted"] += 1
			if vtype == "Workshop Arranged":
				bucket["workshop_arranged"] += 1

		# Province / city / area from any visit type that has them (not only school visits).
		prov = _clean_location(row.get("province"))
		city = _clean_location(row.get("city"))
		area = _clean_location(row.get("area"))
		if prov:
			bucket["_province_counts"][prov] = bucket["_province_counts"].get(prov, 0) + 1
		if city:
			bucket["_city_counts"][city] = bucket["_city_counts"].get(city, 0) + 1
		if area:
			bucket["_area_counts"][area] = bucket["_area_counts"].get(area, 0) + 1

		# Visited Days: credit every matched SME on the visit (e.g. arranger + trainer).
		if row.get("visit_day"):
			day = str(row.visit_day)
			for key in matched_keys:
				stats[key]["_days"].add(day)

	for key, bucket in stats.items():
		bucket["visited_days"] = len(bucket.pop("_days"))
		p_counts = bucket.pop("_province_counts")
		c_counts = bucket.pop("_city_counts")
		a_counts = bucket.pop("_area_counts")
		bucket["province"] = max(p_counts, key=p_counts.get) if p_counts else ""
		bucket["city"] = max(c_counts, key=c_counts.get) if c_counts else ""
		bucket["area"] = max(a_counts, key=a_counts.get) if a_counts else ""

	return stats


def _norm_school(value) -> str:
	"""Case / whitespace-insensitive school key for unique counts."""
	return " ".join(str(value or "").lower().split())


def _norm_me_status(value) -> str:
	"""Normalize Active / Inactive / In-Active."""
	raw = (value or "").strip().lower().replace("-", " ").replace("_", " ")
	raw = " ".join(raw.split())
	if raw == "active":
		return "active"
	if raw in ("inactive", "in active"):
		return "inactive"
	return ""


def _effective_me_status(activity, book_status) -> str:
	"""School is Active when book status is Active, even if the activity field was left blank."""
	activity_n = _norm_me_status(activity)
	book_n = _norm_me_status(book_status)
	if book_n == "inactive" or (activity_n == "inactive" and book_n != "active"):
		return "inactive"
	if book_n == "active" or activity_n == "active":
		return "active"
	return ""


def _staff_candidates(row):
	"""Ordered identity fields for a Field Visit, by activity type."""
	vtype = row.get("type") or ""
	if vtype in ("Marketing", "Visits", "Registration of New Schools"):
		return [row.get("visit_by"), row.get("owner")]
	if vtype == "M&E":
		return [row.get("me_visit_by"), row.get("visit_by"), row.get("owner")]
	if vtype in ("Meeting", "Internal Meeting"):
		return [row.get("mt_visit_by"), row.get("owner")]
	if vtype in (
		"Training",
		"Workshop",
		"Workshop Conducted",
		"Workshop Arranged",
		"Teachers Training Meeting",
	):
		# Trainer first — SMEs often appear as trainer while another officer fills the form.
		return [
			row.get("training_trainer_name"),
			row.get("visit_by"),
			row.get("training_entry_filled_by"),
			row.get("owner"),
		]
	return [
		row.get("visit_by"),
		row.get("me_visit_by"),
		row.get("mt_visit_by"),
		row.get("training_trainer_name"),
		row.get("training_entry_filled_by"),
		row.get("owner"),
	]


def _resolve_staff_keys(row, index):
	"""All distinct SME keys that appear on this visit (preserves candidate order)."""
	keys = []
	seen = set()
	for c in _staff_candidates(row):
		if not c:
			continue
		key = index.get(str(c).strip().lower())
		if key and key not in seen:
			seen.add(key)
			keys.append(key)
	return keys


def _resolve_staff_key(row, index):
	keys = _resolve_staff_keys(row, index)
	return keys[0] if keys else None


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
	per_km_by_key = {
		s["key"]: resolve_per_km_fuel(
			visit_by=s.get("employee_name"),
			owner=s.get("user_id"),
			employee=s.get("employee"),
		)
		for s in staff_rows
	}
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
				COALESCE(fv.travel_distance_km, 0) AS travel_distance_km,
				COALESCE(fv.travel_per_km_rate, 0) AS travel_per_km_rate,
				fv.travel_mode,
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

	grouped: dict[tuple[str, str], list] = defaultdict(list)
	for row in rows:
		staff_key = _resolve_staff_key(row, index)
		if not staff_key or not row.get("visit_day"):
			continue
		grouped[(staff_key, str(row.visit_day))].append(row)

	out = []
	for (staff_key, day), visits in grouped.items():
		per_km = flt(per_km_by_key.get(staff_key) or DEFAULT_PER_KM_FUEL)
		explicit = sum(flt(v.get("travel_cost")) for v in visits)
		if explicit <= 0:
			continue
		km_on_docs = sum(flt(v.get("travel_distance_km")) for v in visits)
		names = [v.get("name") for v in visits if v.get("name") and flt(v.get("travel_cost")) > 0]
		if not names:
			names = [v.get("name") for v in visits if v.get("name")]
		modes = sorted(
			{(v.get("travel_mode") or "").strip() for v in visits if (v.get("travel_mode") or "").strip()}
		)
		bits = []
		for v in visits:
			km = flt(v.get("travel_distance_km"))
			cost = flt(v.get("travel_cost"))
			if cost <= 0:
				continue
			rate = flt(v.get("travel_per_km_rate")) or per_km
			label = v.get("name") or ""
			if km > 0:
				bits.append(_("{0}: {1} km × Rs {2}/km = Rs {3}").format(label, km, rate, cost))
			else:
				bits.append(_("{0}: travel cost Rs {1} (KM blank on document)").format(label, cost))

		out.append(
			{
				"source": _("Field Visit"),
				"name": names[0] if names else "",
				"names": names,
				"staff_key": staff_key,
				"employee_name": key_to_name.get(staff_key) or "",
				"posting_date": day,
				"amount": flt(explicit, 2),
				"km": km_on_docs if km_on_docs > 0 else None,
				"km_on_docs": km_on_docs if km_on_docs else None,
				"km_source": _("On Field Visit") if km_on_docs > 0 else _("Not entered on document"),
				"rate": per_km,
				"travel_mode": ", ".join(modes) or "—",
				"computation": "; ".join(bits) or _("Recorded travel cost"),
				"status": visits[0].get("type") if len(visits) == 1 else _("{0} visits").format(len(visits)),
				"url": f"/field-visit-easy?name={names[0]}" if names else "",
			}
		)
	return out


def _load_expenses(from_date, to_date, staff_rows):
	"""Expense Claims plus recorded Field Visit travel_cost only (no KM estimate)."""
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
