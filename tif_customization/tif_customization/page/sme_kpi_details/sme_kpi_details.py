# Copyright (c) 2026, The Ilm Foundation and contributors
# License: MIT
"""SME KPI Details — activity (70%) + outcome (30%) from Field Visit."""

from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, get_first_day, get_last_day, getdate, today

from tif_customization.tif_customization.api.field_visit_drilldown import (
	_metric_condition,
	get_visit_type_breakdown,
	registered_school_sql,
	school_field_visit_type_sql,
)
from tif_customization.tif_customization.doctype.reporting.reporting import (
	_gazetted_holiday_dates,
	_leave_dates_by_employee,
)
from tif_customization.tif_customization.field_visit_permissions import (
	expand_staff_tokens,
	staff_match_sql,
	visit_day_sql,
)
from tif_customization.tif_customization.model_school import department_count_sql
from tif_customization.tif_customization.page.sme_kpi_sheet.sme_kpi_sheet import (
	_build_rows,
)
from tif_customization.tif_customization.page.smes_target_base___k.smes_target_base_kpi_config import (
	FISCAL_MONTHS,
)
from tif_customization.tif_customization.sme_kpi_policy import (
	increment_scale,
	outcome_targets,
	per_day_points,
	region_label,
	submitted_only,
	weights,
)
from tif_customization.tif_customization.page.smes_target_base___k.smes_target_base___k import (
	_count_actuals,
	_fiscal_year_start,
	_increment_tier,
	_resolve_field_officer,
	_staff_match_tokens,
	get_staff_options as _get_staff_options,
)

ACTIVITY_WEIGHT = 0.70
OUTCOME_WEIGHT = 0.30
SHEET_KEYS = ("karachi", "punjab", "urban", "rural")

# Yearly compulsory mins from KPI Details policy (all areas)
OUTCOME_TARGETS = (
	{"key": "enrolment", "label": _("Enrollment of Participants in Online Course through SME"), "short_label": _("Enrollment of Participants in Online Course through SME"), "target": 50, "metric": "enrolment"},
	{"key": "quiz", "label": _("Quiz Arranged"), "short_label": _("Quiz Arranged"), "target": 1, "metric": "quiz"},
	{"key": "co_curricular", "label": _("Staff Activity / Exhibition / Demo Class"), "short_label": _("Staff Activity / Exhibition / Demo Class"), "target": 1, "metric": "co_curricular"},
	{
		"key": "new_schools",
		"label": _("New Active Registered School"),
		"short_label": _("New Active Registered School"),
		"target": 24,
		"metric": "new_schools",
	},
	{
		"key": "workshop_registration",
		"label": _("Workshop Participants (Onsite)"),
		"short_label": _("Workshop Participants (Onsite)"),
		"target": 148,
		"metric": "workshop_registration",
	},
	{"key": "volunteers", "label": _("Volunteers enrolled through SME"), "short_label": _("Volunteers enrolled through SME"), "target": 25, "metric": "volunteers"},
	{"key": "model_school_a", "label": _("Model School A"), "target": 6, "metric": "model_school_a"},
	{"key": "model_school_b", "label": _("Model School B"), "target": 12, "metric": "model_school_b"},
)

ACTIVITY_KEYS = {
	"half_day_workshop",
	"full_day_session",
	"meeting_ulama",
	"teachers_training_meeting",
	"headoffice_visit",
	"academic_task",
	"other_official",
}

VISIT_DETAIL_PARTS = (
	{"key": "visit_marketing", "label": _("Marketing"), "metric": "new", "count_key": "new"},
	{"key": "visit_monitoring", "label": _("Monitoring"), "metric": "monitoring", "count_key": "monitoring"},
	{"key": "visit_followup", "label": _("Follow up"), "metric": "followup", "count_key": "followup"},
	{"key": "visit_other", "label": _("Other"), "metric": "meeting", "count_key": "meeting"},
)

# Active: schools where any book, workshop, or program is running (distinct school names).
ACTIVE_SCHOOL_SQL = registered_school_sql("fv")
# Kept for model A/B/C split (same as Active Schools).
NEW_SCHOOL_SQL = ACTIVE_SCHOOL_SQL
# New Active Registered: new onboarded schools where TIF services are running.
ONBOARDED_SCHOOL_SQL = f"""(
	(
		fv.type = 'Registration of New Schools'
		OR (fv.type IN ('Marketing', 'Visits') AND IFNULL(fv.marketing_visit_category, '') = 'New')
	)
	AND ({ACTIVE_SCHOOL_SQL})
)"""
# Model 0: school field visits only (not Internal Meeting / Meeting / HO / academic).
SCHOOL_FIELD_VISIT_SQL = school_field_visit_type_sql("fv")
MODEL_0_SQL = f"NOT ({ACTIVE_SCHOOL_SQL}) AND ({SCHOOL_FIELD_VISIT_SQL})"
# Inactive Schools: explicitly marked In-Active on the visit (not the same as Model 0).
# Model 0 = no program running; Inactive = activity / school status set to Inactive.
_INACTIVE_STATUS_SQL = """(
	LOWER(REPLACE(REPLACE(IFNULL(fv.me_activity_status, ''), '-', ' '), '  ', ' ')) IN ('inactive', 'in active')
	OR LOWER(REPLACE(REPLACE(IFNULL(fv.me_mqh_book_status, ''), '-', ' '), '  ', ' ')) IN ('inactive', 'in active')
)"""
INACTIVE_SCHOOL_SQL = f"({SCHOOL_FIELD_VISIT_SQL}) AND ({_INACTIVE_STATUS_SQL})"
# Total Schools = Active ∪ New Registered ∪ Model 0 (matches province dialog).
TOTAL_SCHOOLS_SQL = f"(({ACTIVE_SCHOOL_SQL}) OR ({MODEL_0_SQL}) OR ({ONBOARDED_SCHOOL_SQL}))"

QUIZ_SQL = """
	fv.type = 'Quiz Arranged'
"""

CO_CURRICULAR_SQL = """
	fv.type = 'Co-curricular Activity'
"""


@frappe.whitelist()
def get_report_data(filters=None):
	if not frappe.has_permission("Field Visit", "read"):
		frappe.throw(_("You are not permitted to view Field Visit data."), frappe.PermissionError)

	filters = _parse(filters)
	from_date, to_date = _dates(filters)
	staff = (filters.get("staff") or "").strip()
	fy_start_year = cint(filters.get("fiscal_year_start") or _fiscal_year_start(to_date.year, to_date.month))
	ytd_from = getdate(f"{fy_start_year}-07-01")
	if ytd_from > to_date:
		ytd_from = from_date

	if staff:
		detail = _staff_detail(staff, from_date, to_date, ytd_from, filters, include_months=True)
		return {
			"mode": "detail",
			"from_date": str(from_date),
			"to_date": str(to_date),
			"ytd_from": str(ytd_from),
			"fiscal_year_label": f"{fy_start_year}-{str(fy_start_year + 1)[-2:]}",
			"activity_weight": detail.get("activity_weight"),
			"outcome_weight": detail.get("outcome_weight"),
			**detail,
		}

	rows = []
	officers = _active_officers()
	seen = set()
	from tif_customization.tif_customization.doctype.field_officer.field_officer import _canonical_officer

	for fo in officers:
		canonical = _canonical_officer(fo) or fo
		name = (canonical.get("name1") or canonical.get("user") or "").strip()
		if not name:
			continue
		identity = (
			("employee", canonical.get("employee"))
			if canonical.get("employee")
			else ("user", canonical.get("user").strip().lower())
			if canonical.get("user")
			else ("officer", canonical.get("name"))
		)
		if identity in seen:
			continue
		seen.add(identity)
		fo = canonical
		try:
			row = _staff_detail(
				name, from_date, to_date, ytd_from, filters, officer_row=fo, include_months=False
			)
		except Exception:
			frappe.log_error(frappe.get_traceback(), "SME KPI Details staff row")
			continue
		rows.append(
			{
				"staff": name,
				"staff_label": row.get("staff_label") or name,
				"division": row.get("division") or "",
				"sheet": row.get("sheet"),
				"sheet_label": row.get("sheet_label"),
				"employee": row.get("employee"),
				"working_days": row.get("working_days"),
				"per_day_points": row.get("per_day_points"),
				"activity_actual": row.get("activity_actual"),
				"activity_target": row.get("activity_target"),
				"activity_pct": row.get("activity_pct"),
				"outcome_pct": row.get("outcome_pct"),
				"overall_pct": row.get("overall_pct"),
				"new_schools": _outcome_actual(row, "new_schools"),
				"enrolment": _outcome_actual(row, "enrolment"),
				"quiz": _outcome_actual(row, "quiz"),
				"co_curricular": _outcome_actual(row, "co_curricular"),
			}
		)

	rows.sort(key=lambda r: (-flt(r.get("overall_pct") or 0), (r.get("staff_label") or "").lower()))
	return {
		"mode": "summary",
		"from_date": str(from_date),
		"to_date": str(to_date),
		"ytd_from": str(ytd_from),
		"fiscal_year_label": f"{fy_start_year}-{str(fy_start_year + 1)[-2:]}",
		"activity_weight": weights()[0],
		"outcome_weight": weights()[1],
		"rows": rows,
		"footnotes": _footnotes(),
	}


@frappe.whitelist()
def get_staff_options(txt=""):
	return _get_staff_options(txt=txt)


@frappe.whitelist()
def get_working_days(filters=None):
	filters = _parse(filters)
	from_date, to_date = _dates(filters)
	staff = (filters.get("staff") or "").strip()
	officer = _officer_full(staff) if staff else None
	return _working_days_info(from_date, to_date, (officer or {}).get("employee"))


def _staff_detail(staff, from_date, to_date, ytd_from, filters, officer_row=None, include_months=False):
	officer = _officer_full(staff, officer_row=officer_row)
	sheet = (filters.get("sheet") or "").strip().lower()
	if sheet not in SHEET_KEYS:
		sheet = (officer or {}).get("region") or "karachi"
	if sheet not in SHEET_KEYS:
		sheet = "karachi"

	tokens = _staff_match_tokens(staff, officer)
	if officer:
		emp = officer.get("employee")
		if emp:
			tokens = list({*tokens, *expand_staff_tokens(emp)})
		user = officer.get("user")
		if user:
			tokens = list({*tokens, *expand_staff_tokens(user)})

	wd_info = _working_days_info(from_date, to_date, (officer or {}).get("employee"))
	working_days = cint(filters.get("working_days") or 0) or wd_info["working_days"]

	period_actuals = _enriched_actuals(from_date, to_date, staff, tokens)
	ytd_actuals = _enriched_actuals(ytd_from, to_date, staff, tokens)

	meta = {
		"excel_title": region_label(sheet),
		"per_day_points": per_day_points(sheet),
		"theme": "blue" if sheet in ("punjab", "urban") else "tan",
	}
	rows, monthly_total, _yearly_total = _build_rows(sheet, period_actuals)
	activity_rows = _activity_rows_for_detail(rows, from_date, to_date, tokens)

	activity_target = working_days * meta["per_day_points"]
	activity_actual = flt(monthly_total, 2)
	activity_pct = (activity_actual / activity_target * 100) if activity_target else 0.0

	outcome_rows = []
	outcome_pcts = []
	for cfg in outcome_targets(sheet):
		actual = flt(ytd_actuals.get(cfg["key"], 0))
		target = flt(cfg["target"])
		pct = min(100.0, actual / target * 100) if target else 0.0
		if target:
			outcome_pcts.append(pct)
		outcome_rows.append(
			{
				"key": cfg["key"],
				"label": cfg["label"],
				"metric": cfg["metric"],
				"target": target,
				"actual": actual,
				"percent": flt(pct, 2),
			}
		)
	outcome_pct = sum(outcome_pcts) / len(outcome_pcts) if outcome_pcts else 0.0
	activity_weight, outcome_weight = weights()
	overall_pct = activity_weight * activity_pct + outcome_weight * outcome_pct
	fy_start_year = cint(filters.get("fiscal_year_start") or _fiscal_year_start(to_date.year, to_date.month))

	months = []
	ytd_activity_actual = activity_actual
	ytd_activity_expected = activity_target
	yearly_target_score = 0.0
	if include_months:
		months, ytd_activity_actual, ytd_activity_expected, yearly_target_score = _fiscal_month_rows(
			staff, tokens, officer, sheet, fy_start_year
		)

	ytd_activity_pct = (
		(ytd_activity_actual / ytd_activity_expected * 100) if ytd_activity_expected else 0.0
	)
	yearly_achievement_pct = (
		(ytd_activity_actual / yearly_target_score * 100) if yearly_target_score else 0.0
	)
	increment_tier = _increment_tier(overall_pct)

	visit_bd = get_visit_type_breakdown(
		from_date,
		to_date,
		staff,
		submitted_only=submitted_only(),
		sme_kpi=True,
		staff_tokens=tokens,
	)

	return {
		"staff": staff,
		"staff_label": (officer or {}).get("name") or staff,
		"officer": officer.get("officer") if officer else None,
		"employee": (officer or {}).get("employee"),
		"division": (officer or {}).get("division") or "",
		"sheet": sheet,
		"sheet_label": meta["excel_title"],
		"theme": meta["theme"],
		"per_day_points": meta["per_day_points"],
		"working_days": working_days,
		"working_days_info": wd_info,
		"activity_rows": activity_rows,
		"activity_actual": flt(activity_actual, 2),
		"activity_target": flt(activity_target, 2),
		"activity_pct": flt(activity_pct, 2),
		"outcome_rows": outcome_rows,
		"outcome_pct": flt(outcome_pct, 2),
		"overall_pct": flt(overall_pct, 2),
		"months": months,
		"ytd_activity_actual": flt(ytd_activity_actual, 2),
		"ytd_activity_expected": flt(ytd_activity_expected, 2),
		"ytd_activity_pct": flt(ytd_activity_pct, 2),
		"yearly_target_score": flt(yearly_target_score, 2),
		"yearly_achievement_pct": flt(yearly_achievement_pct, 2),
		"increment_scale": increment_scale(),
		"increment_tier": increment_tier,
		"increment_achieved": (increment_tier or {}).get("increment") or "",
		"fiscal_year_label": f"{fy_start_year}-{str(fy_start_year + 1)[-2:]}",
		"reward_note": _("Highest % Achiever {0}-{1}: Cash Reward with Shield").format(
			fy_start_year, fy_start_year + 1
		),
		"reward_new_schools": _("Highest Registered Schools: Cash Reward"),
		"visit_total": visit_bd.get("total") or 0,
		"visit_breakdown": visit_bd.get("breakdown") or [],
		"footnotes": _footnotes(),
	}


def _visit_type_counts(from_date, to_date, tokens):
	"""Marketing (New), Monitoring (M&E), Follow up, Other (Meetings) — same as SME Summary (Copy)."""
	counts = {}
	for part in VISIT_DETAIL_PARTS:
		metric = part["metric"]
		counts[part["count_key"]] = _visit_count(
			from_date, to_date, tokens, _metric_condition(metric, "fv")
		)
	return counts


def _activity_rows_for_detail(rows, from_date, to_date, tokens):
	visits_row = next((r for r in rows if r.get("key") == "visits"), None)
	rest = [r for r in rows if r.get("key") in ACTIVITY_KEYS]
	if not visits_row:
		return rest

	counts = _visit_type_counts(from_date, to_date, tokens)
	category = visits_row.get("category") or _("Core Responsibility")
	visit_rows = []
	for part in VISIT_DETAIL_PARTS:
		visit_rows.append(
			{
				"key": part["key"],
				"label": part["label"],
				"category": category,
				"per_day_target": "",
				"points": "",
				"actual": cint(counts.get(part["count_key"]) or 0),
				"monthly_points": None,
				"metric": part["metric"],
				"visit_detail": 1,
			}
		)
	visit_rows.append(
		{
			**visits_row,
			"label": _("Visits (total)"),
			"metric": "visits",
			"visit_total": 1,
		}
	)
	return visit_rows + rest


def _enriched_actuals(from_date, to_date, staff, tokens):
	actuals = _count_actuals(
		from_date, to_date, staff, staff_tokens=tokens, submitted_only=submitted_only()
	)
	actuals["enrolment"] = _child_count(
		"Field Visit Enrolment Participant", from_date, to_date, tokens
	)
	actuals["volunteers"] = _child_count("Field Visit Volunteer", from_date, to_date, tokens)
	workshop_children = _child_count(
		"Field Visit Workshop Attendee", from_date, to_date, tokens
	)
	actuals["quiz"] = _visit_count(from_date, to_date, tokens, QUIZ_SQL)
	actuals["co_curricular"] = _visit_count(from_date, to_date, tokens, CO_CURRICULAR_SQL)
	# New Active Registered = new + services running; Active = any program (Model A+B+C).
	actuals["new_schools"] = _distinct_schools(from_date, to_date, tokens, ONBOARDED_SCHOOL_SQL)
	actuals["new_school_registration"] = actuals["new_schools"]
	models = _registered_model_split(from_date, to_date, tokens)
	actuals["model_school_a"] = models["model_a"]
	actuals["model_school_b"] = models["model_b"]
	actuals["model_school_c"] = models["model_c"]
	actuals["active_schools"] = _distinct_schools(from_date, to_date, tokens, ACTIVE_SCHOOL_SQL)
	actuals["model_school_0"] = _distinct_schools(from_date, to_date, tokens, MODEL_0_SQL)
	# Distinct from Model 0: only schools marked Inactive on the Field Visit.
	actuals["inactive_schools"] = _distinct_schools(
		from_date, to_date, tokens, INACTIVE_SCHOOL_SQL
	)
	actuals["total_schools"] = _distinct_schools(from_date, to_date, tokens, TOTAL_SCHOOLS_SQL)
	sum_participants = _training_participants(from_date, to_date, tokens)
	actuals["workshop_registration"] = max(workshop_children, sum_participants)
	online = _online_workshop_stats(from_date, to_date, tokens)
	actuals["online_workshop"] = online["workshops"]
	actuals["online_participants"] = online["participants"]
	return actuals


def _normalize_school_sql(expr: str) -> str:
	"""Lowercase school key; strip spaces/tabs so KPI and drilldown match."""
	# MySQL TRIM() only drops spaces (0x20), not tabs — many school names have trailing tabs.
	cleaned = f"REPLACE(REPLACE(REPLACE({expr}, CHAR(9), ' '), CHAR(10), ' '), CHAR(13), ' ')"
	return f"LOWER(TRIM(REGEXP_REPLACE({cleaned}, ' +', ' ')))"


def _school_expr(alias="fv"):
	a = alias
	raw = f"""COALESCE(
		NULLIF(TRIM({a}.school_name), ''),
		NULLIF(TRIM({a}.pending_school_name), ''),
		NULLIF(TRIM({a}.me_school_name), ''),
		NULLIF(TRIM({a}.mt_institute_or_organization_name), ''),
		NULLIF(TRIM({a}.training_venue_name), ''),
		(
			SELECT NULLIF(TRIM(soa.school_name), '')
			FROM `tabSchool Opening Application` soa
			WHERE soa.name = {a}.reference
			LIMIT 1
		)
	)"""
	return _normalize_school_sql(raw)


def _staff_params(from_date, to_date, tokens):
	params = {"from_date": from_date, "to_date": to_date}
	if tokens:
		params["staff_tokens"] = tuple(t.lower() for t in tokens) or ("__none__",)
	return params


def _staff_where(tokens):
	if not tokens:
		return "1=1"
	from tif_customization.tif_customization.sme_kpi_attribution import kpi_staff_match_sql

	return kpi_staff_match_sql(tokens, "fv", "staff_tokens")


def _child_count(doctype, from_date, to_date, tokens):
	if not frappe.db.exists("DocType", doctype):
		return 0
	visit_day = visit_day_sql("fv")
	params = _staff_params(from_date, to_date, tokens)
	return cint(
		frappe.db.sql(
			f"""
			SELECT COUNT(*)
			FROM `tab{doctype}` c
			INNER JOIN `tabField Visit` fv ON fv.name = c.parent
			WHERE fv.docstatus = 1
			  AND {visit_day} BETWEEN %(from_date)s AND %(to_date)s
			  AND {_staff_where(tokens)}
			""",
			params,
		)[0][0]
		or 0
	)


def _visit_count(from_date, to_date, tokens, extra_sql):
	visit_day = visit_day_sql("fv")
	params = _staff_params(from_date, to_date, tokens)
	return cint(
		frappe.db.sql(
			f"""
			SELECT COUNT(*)
			FROM `tabField Visit` fv
			WHERE fv.docstatus = 1
			  AND {visit_day} BETWEEN %(from_date)s AND %(to_date)s
			  AND {_staff_where(tokens)}
			  AND ({extra_sql})
			""",
			params,
		)[0][0]
		or 0
	)


def _registered_model_split(from_date, to_date, tokens):
	"""Registered schools once each: Model A = 3 departments, B = 2, C = the rest.

	A + B + C equals Registered Schools (active / any program).
	"""
	visit_day = visit_day_sql("fv")
	school = _school_expr("fv")
	dept = department_count_sql("fv")
	params = _staff_params(from_date, to_date, tokens)
	row = frappe.db.sql(
		f"""
		SELECT
			COALESCE(SUM(CASE WHEN dept >= 3 THEN 1 ELSE 0 END), 0) AS model_a,
			COALESCE(SUM(CASE WHEN dept = 2 THEN 1 ELSE 0 END), 0) AS model_b,
			COALESCE(SUM(CASE WHEN dept <= 1 THEN 1 ELSE 0 END), 0) AS model_c
		FROM (
			SELECT {school} AS school, MAX({dept}) AS dept
			FROM `tabField Visit` fv
			WHERE fv.docstatus = 1
			  AND {visit_day} BETWEEN %(from_date)s AND %(to_date)s
			  AND {_staff_where(tokens)}
			  AND ({NEW_SCHOOL_SQL})
			  AND {school} IS NOT NULL
			  AND {school} != ''
			GROUP BY 1
		) schools
		""",
		params,
		as_dict=True,
	)
	found = row[0] if row else {}
	return {
		"model_a": cint(found.get("model_a") or 0),
		"model_b": cint(found.get("model_b") or 0),
		"model_c": cint(found.get("model_c") or 0),
	}


def _online_workshop_stats(from_date, to_date, tokens):
	"""Online workshops and their participants (Field Visits + imported card data)."""
	visit_day = visit_day_sql("fv")
	params = _staff_params(from_date, to_date, tokens)
	row = frappe.db.sql(
		f"""
		SELECT
			COUNT(*) AS workshops,
			COALESCE(SUM(IFNULL(fv.training_no_of_participants, 0)), 0) AS participants
		FROM `tabField Visit` fv
		WHERE fv.docstatus = 1
		  AND {visit_day} BETWEEN %(from_date)s AND %(to_date)s
		  AND {_staff_where(tokens)}
		  AND fv.type IN ('Workshop Conducted', 'Workshop', 'Workshop Arranged', 'Training')
		  AND LOWER(IFNULL(fv.training_mode, '')) LIKE '%%online%%'
		""",
		params,
		as_dict=True,
	)
	found = row[0] if row else {}
	workshops = cint(found.get("workshops") or 0)
	participants = cint(found.get("participants") or 0)
	try:
		from tif_customization.tif_customization.api.online_workshop_import import (
			imported_online_stats,
		)

		imported = imported_online_stats(from_date, to_date, tokens)
		workshops += cint(imported.get("workshops") or 0)
		participants += cint(imported.get("participants") or 0)
	except Exception:
		frappe.log_error(frappe.get_traceback(), "online_workshop_import_stats")
	return {
		"workshops": workshops,
		"participants": participants,
	}


def _distinct_schools(from_date, to_date, tokens, extra_sql):
	visit_day = visit_day_sql("fv")
	school = _school_expr("fv")
	params = _staff_params(from_date, to_date, tokens)
	return cint(
		frappe.db.sql(
			f"""
			SELECT COUNT(*) FROM (
				SELECT {school} AS school
				FROM `tabField Visit` fv
				WHERE fv.docstatus = 1
				  AND {visit_day} BETWEEN %(from_date)s AND %(to_date)s
				  AND {_staff_where(tokens)}
				  AND ({extra_sql})
				  AND {school} IS NOT NULL
				  AND {school} != ''
				GROUP BY 1
			) t
			""",
			params,
		)[0][0]
		or 0
	)


def _training_participants(from_date, to_date, tokens):
	visit_day = visit_day_sql("fv")
	params = _staff_params(from_date, to_date, tokens)
	return cint(
		frappe.db.sql(
			f"""
			SELECT COALESCE(SUM(COALESCE(fv.training_no_of_participants, 0)), 0)
			FROM `tabField Visit` fv
			WHERE fv.docstatus = 1
			  AND fv.type IN ('Workshop Conducted', 'Workshop')
			  AND {visit_day} BETWEEN %(from_date)s AND %(to_date)s
			  AND {_staff_where(tokens)}
			""",
			params,
		)[0][0]
		or 0
	)


def _working_days_info(from_date, to_date, employee=None, cutoff_today=True):
	start = getdate(from_date)
	end = getdate(to_date)
	if cutoff_today:
		cutoff = getdate(today())
		if end > cutoff:
			end = cutoff
	if start > end:
		return {
			"working_days": 0,
			"calendar_days": 0,
			"sundays": 0,
			"gazetted": 0,
			"leave_days": 0,
			"employee": employee,
		}

	holidays = _gazetted_holiday_dates(start, end)
	leave = set()
	if employee:
		leave = (_leave_dates_by_employee(start, end, [employee]) or {}).get(employee) or set()

	sundays = gazetted = leave_days = working = 0
	calendar = 0
	cur = start
	while cur <= end:
		calendar += 1
		is_sunday = cur.weekday() == 6
		is_holiday = cur in holidays
		is_leave = cur in leave
		if is_sunday:
			sundays += 1
		elif is_holiday:
			gazetted += 1
		elif is_leave:
			leave_days += 1
		else:
			working += 1
		cur = add_days(cur, 1)

	return {
		"working_days": working,
		"calendar_days": calendar,
		"sundays": sundays,
		"gazetted": gazetted,
		"leave_days": leave_days,
		"employee": employee,
	}


def _officer_full(staff, officer_row=None):
	if officer_row:
		from tif_customization.tif_customization.doctype.field_officer.field_officer import _canonical_officer

		return _officer_from_row(_canonical_officer(officer_row) or officer_row)
	meta = _resolve_field_officer(staff)
	if not meta or not meta.get("officer"):
		return meta
	row = frappe.db.get_value(
		"Field Officer",
		meta["officer"],
		["name", "name1", "user", "employee", "division", "status"],
		as_dict=True,
	)
	if not row:
		return meta
	return _officer_from_row(row)


def _officer_from_row(row):
	from tif_customization.tif_customization.doctype.field_officer.field_officer import division_to_region

	region = division_to_region(row.get("division")) or "karachi"
	return {
		"officer": row.get("name") or row.get("officer"),
		"name": row.get("name1") or row.get("name"),
		"user": row.get("user"),
		"employee": row.get("employee"),
		"division": row.get("division"),
		"region": region,
	}


def _active_officers():
	if not frappe.db.exists("DocType", "Field Officer"):
		return []
	return frappe.get_all(
		"Field Officer",
		filters={"status": "Active"},
		fields=["name", "name1", "user", "employee", "division"],
		order_by="name1 asc",
	)


def _outcome_actual(detail, key):
	for row in detail.get("outcome_rows") or []:
		if row.get("key") == key:
			return cint(row.get("actual") or 0)
	return 0


def _fiscal_month_rows(staff, tokens, officer, sheet, fy_start):
	"""Jul–Jun activity points / % using each month's own working days."""
	per_day = per_day_points(sheet)
	employee = (officer or {}).get("employee")
	today_d = getdate(today())
	out = []
	ytd_actual = 0.0
	ytd_expected = 0.0
	year_expected = 0.0

	for month_num, short in FISCAL_MONTHS:
		year = fy_start if month_num >= 7 else fy_start + 1
		start = get_first_day(f"{year}-{month_num:02d}-01")
		end = get_last_day(start)
		wd_full = _working_days_info(start, end, employee, cutoff_today=False)
		year_expected += wd_full["working_days"] * per_day
		elapsed = start <= today_d
		row = {
			"month": month_num,
			"year": year,
			"label": f"{short}-{str(year)[-2:]}",
			"score": None,
			"percent": None,
			"expected": None,
			"working_days": wd_full["working_days"],
			"elapsed": elapsed,
		}
		if elapsed:
			actual_end = end if end <= today_d else today_d
			wd = _working_days_info(start, actual_end, employee, cutoff_today=True)
			expected = wd["working_days"] * per_day
			actuals = _enriched_actuals(start, actual_end, staff, tokens)
			_rows, monthly_total, _yearly = _build_rows(sheet, actuals)
			score = flt(monthly_total, 2)
			percent = (score / expected * 100) if expected else 0.0
			row.update(
				{
					"score": score,
					"percent": flt(percent, 2),
					"expected": flt(expected, 2),
					"working_days": wd["working_days"],
				}
			)
			ytd_actual += score
			ytd_expected += expected
		out.append(row)

	return out, ytd_actual, ytd_expected, year_expected


def _footnotes():
	return [
		_("Only submitted Field Visits are counted. Draft documents are excluded."),
		_(
			"Activity % = period points ÷ (working days × daily points). Daily points: Karachi {0}, Punjab {1}, Urban {2}, Rural {3}."
		).format(
			per_day_points("karachi"),
			per_day_points("punjab"),
			per_day_points("urban"),
			per_day_points("rural"),
		),
		_("Outcome % = average of yearly compulsory mins (YTD). A minimum of 0 is skipped for that region."),
		_(
			"Overall % = {0}% activity + {1}% outcome. Annual increment band uses Overall %."
		).format(flt(weights()[0] * 100, 0), flt(weights()[1] * 100, 0)),
		_("* Model School A: Affiliated with at least one Program of 3 departments."),
		_("** Model School B: Affiliated with at least one Program of 2 departments."),
		_("*** Total expected target points depend on total no of working days."),
	]


def _parse(filters):
	if isinstance(filters, str):
		try:
			return json.loads(filters) or {}
		except Exception:
			return {}
	return filters or {}


def _dates(filters):
	today_d = getdate()
	from_date = getdate(filters.get("from_date") or today_d.replace(day=1))
	to_date = getdate(filters.get("to_date") or today_d)
	if from_date > to_date:
		frappe.throw(_("From Date cannot be after To Date."))
	return from_date, to_date
