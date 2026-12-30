import json

import frappe
from frappe import _
from frappe.utils import cint, flt, get_first_day, get_last_day, getdate


from tif_customization.tif_customization.api.field_visit_drilldown import (
	_yes_field_sql,
	get_visit_type_breakdown,
	kpi_visits_sql,
)
from tif_customization.tif_customization.field_visit_permissions import staff_match_sql, visit_day_sql
from tif_customization.tif_customization.page.smes_target_base___k.smes_target_base_kpi_config import (
	FISCAL_MONTHS,
	KPI_ACTIVITIES,
	REGION_KEYS,
	REGION_LABELS,
)
from tif_customization.tif_customization.sme_kpi_calendar import kpi_employee
from tif_customization.tif_customization.sme_kpi_policy import (
	collect_actuals,
	increment_scale,
	outcome_percent,
	overall_percent,
	per_day_points,
	points_for,
	region_label,
	resolve_working_days,
	score_actuals,
	score_row,
	submitted_only,
)


@frappe.whitelist()
def get_report_data(filters=None):
	filters = _parse_filters(filters)
	if not frappe.has_permission("Field Visit", "read"):
		frappe.throw(_("You are not permitted to view Field Visit data."))

	from_date, to_date = _resolve_date_range(filters)
	fiscal_year_start = cint(
		filters.get("fiscal_year_start") or _fiscal_year_start(to_date.year, to_date.month)
	)
	staff = (filters.get("staff") or "").strip()
	officer_meta = _resolve_field_officer(staff)
	# Prefer explicit region filter, else officer Type/Division from Field Officer
	region = (filters.get("region") or "").strip().lower()
	if region not in REGION_KEYS:
		region = (officer_meta or {}).get("region") or ""
	if region not in REGION_KEYS:
		region = "karachi"

	# Expand staff match tokens (name + user email) for Field Visit ownership
	staff_tokens = _staff_match_tokens(staff, officer_meta)
	employee = None
	if officer_meta and officer_meta.get("officer"):
		employee = kpi_employee(
			frappe.db.get_value("Field Officer", officer_meta.get("officer"), "employee"),
			officer_meta.get("name"),
			officer_meta.get("user"),
		)
	working_days = resolve_working_days(filters, from_date, to_date, employee)

	actuals = collect_actuals(from_date, to_date, staff, staff_tokens)
	from tif_customization.tif_customization.page.sme_kpi_details.sme_kpi_details import _enriched_actuals

	ytd_from = getdate(f"{fiscal_year_start}-07-01")
	if ytd_from > to_date:
		ytd_from = from_date
	ytd_actuals = _enriched_actuals(ytd_from, to_date, staff, staff_tokens)
	activity_rows = _build_activity_rows(actuals, working_days, ytd_actuals=ytd_actuals)
	region_totals = _build_region_totals(activity_rows, working_days)

	fiscal_by_region = {
		rk: _build_fiscal_month_scores(
			staff, fiscal_year_start, rk, working_days, staff_tokens=staff_tokens, filters=filters, employee=employee
		)
		for rk in REGION_KEYS
	}

	# Increment tier uses the officer's assigned region (Excel sheet type)
	outcome_by_region = {rk: outcome_percent(rk, ytd_actuals) for rk in REGION_KEYS}
	overall_by_region = {
		rk: overall_percent(region_totals[rk]["percent"], outcome_by_region[rk]) for rk in REGION_KEYS
	}
	focus_percent = overall_by_region.get(region) or 0
	visit_bd = get_visit_type_breakdown(
		from_date,
		to_date,
		staff,
		submitted_only=submitted_only(),
		sme_kpi=True,
		staff_tokens=staff_tokens,
	)

	return {
		"foundation_title": _("The ILM Foundation"),
		"sheet_title": _("SMEs Target Base - KPIs"),
		"regions": [
			{
				"key": rk,
				"label": region_label(rk) or REGION_LABELS[rk],
				"theme": "blue" if rk in ("punjab", "urban") else "tan",
			}
			for rk in REGION_KEYS
		],
		"focus_region": region,
		"focus_region_label": region_label(region) or REGION_LABELS.get(region, region),
		"officer": officer_meta,
		"per_day_points_row": {
			rk: per_day_points(rk) for rk in REGION_KEYS
		},
		"activity_rows": activity_rows,
		"summary_rows": [
			{
				"label": _("No of Working Days"),
				"values": {rk: working_days for rk in REGION_KEYS},
			},
			{
				"label": _("Per day Target Points"),
				"values": {rk: per_day_points(rk) for rk in REGION_KEYS},
			},
			{
				"label": _("Total Expected Targets Points Monthly ***"),
				"values": {rk: region_totals[rk]["expected"] for rk in REGION_KEYS},
				"bold": True,
			},
			{
				"label": _("Total Achieve Points Monthly"),
				"values": {rk: region_totals[rk]["achieved"] for rk in REGION_KEYS},
				"bold": True,
			},
			{
				"label": _("Activity %"),
				"values": {rk: flt(region_totals[rk]["percent"], 2) for rk in REGION_KEYS},
				"bold": True,
				"suffix": "%",
			},
			{
				"label": _("Outcome %"),
				"values": {rk: flt(outcome_by_region[rk], 2) for rk in REGION_KEYS},
				"suffix": "%",
			},
			{
				"label": _("Overall %"),
				"values": {rk: flt(overall_by_region[rk], 2) for rk in REGION_KEYS},
				"bold": True,
				"suffix": "%",
			},
		],
		"staff": staff,
		"staff_label": _staff_label(staff, officer_meta),
		"from_date": str(from_date),
		"to_date": str(to_date),
		"fiscal_year_start": fiscal_year_start,
		"fiscal_year_label": f"{fiscal_year_start}-{str(fiscal_year_start + 1)[-2:]}",
		"working_days": working_days,
		"ytd_from": str(ytd_from),
		"submitted_only": 1 if submitted_only() else 0,
		"fiscal_by_region": fiscal_by_region,
		"increment_scale": increment_scale(),
		"increment_tier": _increment_tier(focus_percent),
		"visit_total": visit_bd.get("total") or 0,
		"visit_breakdown": visit_bd.get("breakdown") or [],
		"footnotes": [
			_("* Model School A: Affiliated with at least one Program of 3 departments."),
			_("** Model School B: Affiliated with at least one Program of 2 departments."),
			_("Total expected target points depend on total number of working days."),
			_("Officer Type / Division selects which Excel sheet targets apply (Karachi / Urban / Rural)."),
			_("Visits excludes workshops, meetings and official tasks, which earn points on their own rows. Total visits above still counts every Field Visit. Click any Act number to see those documents."),
			_("Working days exclude each SME's weekly offs, holidays, approved leave and days outside employment."),
		],
		"reward_note": _("Highest % Achiever {0}-{1}: Cash Reward with Shield").format(
			fiscal_year_start, fiscal_year_start + 1
		),
	}


def _resolve_field_officer(staff):
	if not staff or not frappe.db.exists("DocType", "Field Officer"):
		return None
	from tif_customization.tif_customization.doctype.field_officer.field_officer import get_officer_region

	meta = get_officer_region(staff_name=staff)
	if not meta or not meta.get("officer"):
		return None
	return meta


def _staff_match_tokens(staff, officer_meta=None):
	from tif_customization.tif_customization.field_visit_permissions import expand_staff_tokens

	tokens = set(expand_staff_tokens(staff))
	if officer_meta:
		for key in ("name", "user", "officer"):
			val = (officer_meta.get(key) or "").strip()
			if val:
				tokens.update(expand_staff_tokens(val))
	return [t for t in tokens if t]


def _staff_label(staff, officer_meta=None):
	if officer_meta and officer_meta.get("name"):
		div = officer_meta.get("division") or ""
		return f"{officer_meta['name']}" + (f" ({div})" if div else "")
	if not staff:
		return _("All Field Staff")
	return staff



def _build_activity_rows(actuals, working_days, ytd_actuals=None):
	rows = [
		{
			"key": "per_day_points",
			"label": _("Per Day Points to be achieved by each SME"),
			"category": "",
			"is_header": True,
			"regions": {
				rk: {
					"per_day_target": None,
					"points": per_day_points(rk),
					"yearly": None,
					"actual": None,
					"achieved_points": None,
				}
				for rk in REGION_KEYS
			},
		}
	]

	keys = []
	for rk in REGION_KEYS:
		for cfg in points_for(rk):
			if cfg["activity_key"] not in keys:
				keys.append(cfg["activity_key"])

	for key in keys:
		regions = {}
		label = key
		category = ""
		for rk in REGION_KEYS:
			cfg = next((row for row in points_for(rk) if row["activity_key"] == key), None) or {}
			label = cfg.get("activity_label") or label
			category = cfg.get("category") or category
			actual = flt(actuals.get(key, 0))
			if (
				ytd_actuals is not None
				and cfg
				and (cfg.get("score_mode") or "Monthly").strip() != "Monthly"
				and key in ytd_actuals
			):
				actual = flt(ytd_actuals.get(key, 0))
			monthly, _yearly = (None, None)
			if cfg:
				monthly, _yearly = score_row(cfg, actual)
			regions[rk] = {
				"per_day_target": _display_value(cfg.get("per_day_target")),
				"points": _display_value(cfg.get("points_display")),
				"yearly": cfg.get("yearly_target") or None,
				"actual": actual,
				"achieved_points": flt(monthly or 0),
				"yearly_row": bool(
					ytd_actuals is not None
					and cfg
					and (cfg.get("score_mode") or "Monthly").strip() != "Monthly"
				),
			}
		rows.append(
			{
				"key": key,
				"metric": "kpi_visits" if key == "visits" else key,
				"label": label,
				"category": category,
				"is_header": False,
				"regions": regions,
			}
		)
	return rows


def _build_region_totals(activity_rows, working_days):
	totals = {}
	for rk in REGION_KEYS:
		achieved = 0.0
		for row in activity_rows:
			if row.get("is_header"):
				continue
			achieved += flt((row.get("regions") or {}).get(rk, {}).get("achieved_points"))
		expected = working_days * per_day_points(rk)
		totals[rk] = {
			"expected": flt(expected),
			"achieved": flt(achieved),
			"percent": (achieved / expected * 100) if expected else 0,
		}
	return totals


@frappe.whitelist()
def get_staff_options(txt=""):
	"""Prefer Active Field Officers (with Type/Division + User); fall back to visit names."""
	txt = (txt or "").strip()
	params = {}
	txt_filter = ""
	if txt:
		txt_filter = "AND (fo.name1 LIKE %(txt)s OR fo.user LIKE %(txt)s OR fo.division LIKE %(txt)s)"
		params["txt"] = f"%{txt}%"

	officers = []
	if frappe.db.exists("DocType", "Field Officer"):
		officers = frappe.db.sql(
			f"""
			SELECT fo.name1 AS value, fo.user, fo.division, fo.employee
			FROM `tabField Officer` fo
			WHERE fo.status = 'Active'
			  AND IFNULL(fo.name1, '') != ''
			  {txt_filter}
			ORDER BY fo.name1
			LIMIT 50
			""",
			params,
			as_dict=True,
		)

	if officers:
		return [
			{
				"value": r.value,
				"description": " · ".join(
					[x for x in [r.division, r.user, r.employee] if x]
				),
			}
			for r in officers
		]

	params2 = {}
	txt_filter2 = ""
	if txt:
		txt_filter2 = "AND staff_name LIKE %(txt)s"
		params2["txt"] = f"%{txt}%"

	rows = frappe.db.sql(
		f"""
		SELECT DISTINCT staff_name FROM (
			SELECT NULLIF(TRIM(visit_by), '') AS staff_name FROM `tabField Visit` WHERE docstatus < 2
			UNION
			SELECT NULLIF(TRIM(me_visit_by), '') FROM `tabField Visit` WHERE docstatus < 2
			UNION
			SELECT NULLIF(TRIM(training_trainer_name), '') FROM `tabField Visit` WHERE docstatus < 2
			UNION
			SELECT NULLIF(TRIM(training_entry_filled_by), '') FROM `tabField Visit` WHERE docstatus < 2
			UNION
			SELECT NULLIF(TRIM(owner), '') FROM `tabField Visit` WHERE docstatus < 2
		) t
		WHERE staff_name IS NOT NULL AND staff_name != ''
		{txt_filter2}
		ORDER BY staff_name
		LIMIT 50
		""",
		params2,
		as_dict=True,
	)
	return [{"value": r.staff_name, "description": r.staff_name} for r in rows if r.staff_name]


def _parse_filters(filters):
	if isinstance(filters, str):
		try:
			return json.loads(filters) or {}
		except Exception:
			return {}
	return filters or {}


def _resolve_date_range(filters):
	today = getdate()
	from_raw = filters.get("from_date")
	to_raw = filters.get("to_date")

	if from_raw and to_raw:
		from_date = getdate(from_raw)
		to_date = getdate(to_raw)
	elif filters.get("month") and filters.get("year"):
		# backward compatibility
		year = cint(filters.get("year") or today.year)
		month = cint(filters.get("month") or today.month)
		from_date = get_first_day(f"{year}-{month:02d}-01")
		to_date = get_last_day(from_date)
	else:
		from_date = get_first_day(today)
		to_date = today

	if from_date > to_date:
		frappe.throw(_("From Date cannot be after To Date."))

	return from_date, to_date


def _fiscal_year_start(year, month):
	return year if month >= 7 else year - 1


def _fiscal_year_bounds(fy_start):
	start = getdate(f"{fy_start}-07-01")
	end = getdate(f"{fy_start + 1}-06-30")
	return start, end


def _staff_filter_sql(staff_tokens=None):
	"""Match visit staff fields against any of the officer name/user tokens."""
	if not staff_tokens:
		return """
		AND (
			%(staff)s IS NULL OR %(staff)s = ''
			OR COALESCE(visit_by, '') = %(staff)s
			OR COALESCE(me_visit_by, '') = %(staff)s
			OR COALESCE(training_trainer_name, '') = %(staff)s
			OR COALESCE(training_entry_filled_by, '') = %(staff)s
			OR owner = %(staff)s
			OR COALESCE(visit_by, '') LIKE %(staff_like)s
			OR COALESCE(me_visit_by, '') LIKE %(staff_like)s
			OR COALESCE(training_trainer_name, '') LIKE %(staff_like)s
			OR COALESCE(training_entry_filled_by, '') LIKE %(staff_like)s
		)
		"""
	# Token list match (name + linked user)
	return """
		AND (
			LOWER(TRIM(IFNULL(visit_by, ''))) IN %(staff_tokens)s
			OR LOWER(TRIM(IFNULL(me_visit_by, ''))) IN %(staff_tokens)s
			OR LOWER(TRIM(IFNULL(mt_visit_by, ''))) IN %(staff_tokens)s
			OR LOWER(TRIM(IFNULL(training_trainer_name, ''))) IN %(staff_tokens)s
			OR LOWER(TRIM(IFNULL(training_entry_filled_by, ''))) IN %(staff_tokens)s
			OR LOWER(TRIM(IFNULL(owner, ''))) IN %(staff_tokens)s
		)
	"""


def _visit_date_expr(type_field):
	from tif_customization.tif_customization.field_visit_permissions import scope_date_expr

	if type_field == "Marketing":
		expr = "COALESCE(visit_date, DATE(timestamp))"
	elif type_field == "M&E":
		expr = "COALESCE(me_visit_date, me_starting_date, DATE(me_timestamp))"
	elif type_field == "Training":
		expr = "COALESCE(training_date, DATE(training_timestamp), visit_date, DATE(creation))"
	else:
		expr = "COALESCE(modified, creation)"
	# Province / City scope (only active inside report code that opts in).
	return scope_date_expr(expr, None)


def _count_actuals(from_date, to_date, staff, staff_tokens=None, submitted_only=False):
	tokens = staff_tokens or ([staff] if staff else [])
	staff_params = {
		"from_date": from_date,
		"to_date": to_date,
		"staff": staff or None,
		"staff_like": f"%{staff}%" if staff else "%",
		"staff_tokens": tuple(t.lower() for t in tokens) if tokens else ("",),
	}
	from tif_customization.tif_customization.sme_kpi_attribution import kpi_staff_match_sql

	staff_sql = (
		"AND " + kpi_staff_match_sql(tokens, alias=None)
		if staff
		else _staff_filter_sql(None)
	)

	counts = {a["metric"]: 0 for a in KPI_ACTIVITIES}

	visit_day = visit_day_sql("fv")
	visit_day_unaliased = visit_day_sql("`tabField Visit`")
	staff_match = kpi_staff_match_sql(tokens, "fv", "staff_tokens") if staff else "AND 1=1"
	ds = "docstatus = 1" if submitted_only else "docstatus < 2"
	ds_fv = f"fv.{ds}"

	# Every Field Visit in the date range, for "Total Visits" displays only.
	counts["all_visits"] = _scalar_count(
		f"""
		SELECT COUNT(*) FROM `tabField Visit` fv
		WHERE {ds_fv}
		AND {visit_day} BETWEEN %(from_date)s AND %(to_date)s
		{"AND " + staff_match if staff else ""}
		""",
		staff_params,
	)

	# Scored visits exclude activity types that already earn points on their own row.
	counts["visits"] = _scalar_count(
		f"""
		SELECT COUNT(*) FROM `tabField Visit` fv
		WHERE {ds_fv}
		AND {kpi_visits_sql("fv")}
		AND {visit_day} BETWEEN %(from_date)s AND %(to_date)s
		{"AND " + staff_match if staff else ""}
		""",
		staff_params,
	)

	counts["half_day_workshop"] = _scalar_count(
		f"""
		SELECT COUNT(*) FROM `tabField Visit`
		WHERE {ds} AND type IN ('Training', 'Workshop', 'Workshop Conducted', 'Workshop Arranged')
		AND LOWER(COALESCE(training_session_category, '')) LIKE '%%half%%'
		AND {visit_day_unaliased} BETWEEN %(from_date)s AND %(to_date)s
		{staff_sql}
		""",
		staff_params,
	)

	counts["full_day_session"] = _scalar_count(
		f"""
		SELECT COUNT(*) FROM `tabField Visit`
		WHERE {ds} AND type IN ('Training', 'Workshop', 'Workshop Conducted', 'Workshop Arranged')
		AND LOWER(COALESCE(training_session_category, '')) NOT LIKE '%%half%%'
		AND {visit_day_unaliased} BETWEEN %(from_date)s AND %(to_date)s
		{staff_sql}
		""",
		staff_params,
	)

	counts["meeting_ulama"] = _scalar_count(
		f"""
		SELECT COUNT(*) FROM `tabField Visit` fv
		WHERE {ds_fv}
		AND {visit_day} BETWEEN %(from_date)s AND %(to_date)s
		AND (
			fv.type IN ('Meeting', 'Meeting with Ulama and Educationist')
			OR (
				fv.type IN ('Marketing', 'Visits')
				AND (
					LOWER(COALESCE(fv.meeting_with, '')) LIKE '%%ulama%%'
					OR LOWER(COALESCE(fv.meeting_with, '')) LIKE '%%educationist%%'
					OR LOWER(COALESCE(fv.designation, '')) LIKE '%%ulama%%'
				)
			)
		)
		{"AND " + staff_match if staff else ""}
		""",
		staff_params,
	)

	counts["teachers_training_meeting"] = _scalar_count(
		f"""
		SELECT COUNT(*) FROM `tabField Visit` fv
		WHERE {ds_fv}
		AND {visit_day} BETWEEN %(from_date)s AND %(to_date)s
		AND (
			fv.type = 'Teachers Training Meeting'
			OR (fv.type = 'M&E' AND {_yes_field_sql("me_teachers_training_session")})
		)
		{"AND " + staff_match if staff else ""}
		""",
		staff_params,
	)

	counts["headoffice_visit"] = _scalar_count(
		f"""
		SELECT COUNT(*) FROM `tabField Visit` fv
		WHERE {ds_fv}
		AND {visit_day} BETWEEN %(from_date)s AND %(to_date)s
		AND (
			fv.type = 'Headoffice/ Regional Office/ Out of Station Visit'
			OR LOWER(COALESCE(fv.reference, '')) LIKE '%%head%%office%%'
			OR LOWER(COALESCE(fv.reference, '')) LIKE '%%regional office%%'
			OR LOWER(COALESCE(fv.reference, '')) LIKE '%%out of station%%'
			OR LOWER(COALESCE(fv.me_new_school_address, '')) LIKE '%%head%%office%%'
		)
		{"AND " + staff_match if staff else ""}
		""",
		staff_params,
	)

	counts["academic_task"] = _scalar_count(
		f"""
		SELECT COUNT(*) FROM `tabField Visit` fv
		WHERE {ds_fv}
		AND fv.type IN ('Academic Task', 'Academic', 'Academic / Other Official Tasks')
		AND {visit_day} BETWEEN %(from_date)s AND %(to_date)s
		{"AND " + staff_match if staff else ""}
		""",
		staff_params,
	)

	counts["other_official"] = _scalar_count(
		f"""
		SELECT COUNT(*) FROM `tabField Visit` fv
		WHERE {ds_fv}
		AND fv.type IN ('Other Official Tasks', 'Internal Meeting')
		AND {visit_day} BETWEEN %(from_date)s AND %(to_date)s
		{"AND " + staff_match if staff else ""}
		""",
		staff_params,
	)

	counts["new_school_registration"] = _scalar_count(
		f"""
		SELECT COUNT(*) FROM `tabField Visit`
		WHERE {ds} AND (
			type = 'Registration of New Schools'
			OR (type IN ('Marketing', 'Visits') AND marketing_visit_category = 'New')
		)
		AND {visit_day_unaliased} BETWEEN %(from_date)s AND %(to_date)s
		{staff_sql}
		""",
		staff_params,
	)

	counts["workshop_registration"] = _scalar_count(
		f"""
		SELECT COALESCE(SUM(COALESCE(training_no_of_participants, 0)), 0)
		FROM `tabField Visit`
		WHERE {ds} AND type IN ('Workshop Conducted', 'Workshop')
		AND {visit_day_unaliased} BETWEEN %(from_date)s AND %(to_date)s
		{staff_sql}
		""",
		staff_params,
	)

	counts["quiz"] = _scalar_count(
		f"""
		SELECT COUNT(*) FROM `tabField Visit` fv
		WHERE {ds_fv}
		AND fv.type = 'Quiz Arranged'
		AND {visit_day} BETWEEN %(from_date)s AND %(to_date)s
		{"AND " + staff_match if staff else ""}
		""",
		staff_params,
	)

	counts["co_curricular"] = _scalar_count(
		f"""
		SELECT COUNT(*) FROM `tabField Visit`
		WHERE {ds} AND type = 'Co-curricular Activity'
		AND {visit_day_unaliased} BETWEEN %(from_date)s AND %(to_date)s
		{staff_sql}
		""",
		staff_params,
	)

	# Enrolment / model schools — no dedicated Field Visit fields yet
	counts["enrolment"] = 0
	counts["model_school_a"] = 0
	counts["model_school_b"] = 0

	return counts


def _scalar_count(query, params):
	return cint(frappe.db.sql(query, params)[0][0] or 0)


def _build_fiscal_month_scores(
	staff, fiscal_year_start, region, working_days, staff_tokens=None, filters=None, employee=None
):
	results = []
	override = cint((filters or {}).get("working_days") or 0)

	for month_num, short_label in FISCAL_MONTHS:
		year = fiscal_year_start if month_num >= 7 else fiscal_year_start + 1
		from_date = get_first_day(f"{year}-{month_num:02d}-01")
		to_date = get_last_day(from_date)
		month_days = override or resolve_working_days({}, from_date, to_date, employee)
		if not month_days and from_date > getdate():
			month_days = working_days
		actuals = collect_actuals(from_date, to_date, staff, staff_tokens)
		score, _yearly, _lines = score_actuals(region, actuals)
		expected = month_days * per_day_points(region)
		pct = (score / expected * 100) if expected else 0
		results.append(
			{
				"month": month_num,
				"year": year,
				"label": f"{short_label}-{str(year)[-2:]}",
				"score": flt(score, 2),
				"percent": flt(pct, 2),
			}
		)

	return results


def _increment_tier(percent):
	for row in increment_scale():
		max_p = row.get("max_percent")
		if max_p is None:
			return row
		if percent < max_p:
			return row
	scale = increment_scale()
	return scale[-1] if scale else {"label": "", "increment": ""}


def _display_value(value):
	if value in (None, "", 0, "0"):
		return None
	return value


def _points_for_scoring(cfg):
	if cfg.get("calc_points") not in (None, ""):
		return flt(cfg.get("calc_points"))

	points = cfg.get("points")
	if isinstance(points, str) and "-" in points:
		return flt(points.split("-")[-1])
	return flt(points)
