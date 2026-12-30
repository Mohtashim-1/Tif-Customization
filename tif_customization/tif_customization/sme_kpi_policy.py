"""SME KPI points policy. Reports read SME KPI Settings, then fall back to these defaults."""

from __future__ import annotations

import time

import frappe
from frappe.utils import cint, flt

REGION_KEYS = ("karachi", "punjab", "urban", "rural")

POLICY_NOTE = (
	"Monthly points = actual × Score Points, for rows whose Score Mode is Monthly. "
	"Yearly rows do not add to monthly points. Yearly points = (Points Shown ÷ Yearly Target) × actual, "
	"up to the Points Shown for that row. "
	"The Visits row excludes workshops, meetings and official tasks, which earn points on their own rows. "
	"Expected monthly points = working days × Daily Target Points. "
	"Working days exclude the employee's weekly offs (from the shift Holiday List), holidays, approved leave and days outside employment. "
	"Overall % = Activity Weight × activity % + Outcome Weight × outcome %. "
	"Head office and other official tasks are ranges on the sheet; Score Points is the number one such activity earns. "
	"Change any of these values here and refresh the SME reports."
)

DEFAULT_REGIONS = (
	{"region": "karachi", "label": "Karachi", "per_day_points": 6},
	{"region": "punjab", "label": "Punjab", "per_day_points": 5},
	{"region": "urban", "label": "Other Province Urban Areas", "per_day_points": 5},
	{"region": "rural", "label": "Other Province Rural Areas", "per_day_points": 4},
)

DEFAULT_INCREMENTS = (
	{"label": "Below 60%", "max_percent": 60, "increment": "0%"},
	{"label": "Below 70%", "max_percent": 70, "increment": "4%"},
	{"label": "Below 80%", "max_percent": 80, "increment": "6%"},
	{"label": "Below 90%", "max_percent": 90, "increment": "8%"},
	{"label": "Below 100%", "max_percent": 100, "increment": "10%"},
	{"label": "Above 100%", "max_percent": None, "increment": "15% - 25%"},
)

ACTIVITY_LABELS = {
	"visits": "Visits (Marketing, Monitoring, Follow up etc)",
	"half_day_workshop": "Half Day Workshop",
	"full_day_session": "Full Day Session",
	"meeting_ulama": "Meeting with Ulama and Educationist",
	"teachers_training_meeting": "Teachers Training Meeting",
	"headoffice_visit": "Headoffice / Regional Office / Out of Station Visit",
	"academic_task": "Academic Task",
	"other_official": "Other Official Tasks",
	"enrolment": "Enrolment of Participant in ELP/ TECC/ 90 Days TTC/ Online Tajweed Customize Course",
	"co_curricular": "Co-curricular Activities (Quiz, Demo Class, Intro in School Functions/ Exhibitions, etc.)",
	"new_school_registration": "Registration of New Schools (Mutalae Quran / Noorani Qaida)",
	"workshop_registration": "Registration of Participant in One Day / Full Day Workshop",
	"volunteers": "Enrolment of Volunteers",
	"model_school_a": "Model School A *",
	"model_school_b": "Model School B **",
}

OUTCOME_LABELS = {
	"enrolment": "Enrollment of Participants in Online Course through SME",
	"quiz": "Quiz Arranged",
	"co_curricular": "Staff Activity / Exhibition / Demo Class",
	"new_schools": "New Active Registered School",
	"workshop_registration": "Workshop Participants (Onsite)",
	"volunteers": "Volunteers enrolled through SME",
	"model_school_a": "Model School A",
	"model_school_b": "Model School B",
}


def _point(region, key, category, mode, per_day, display, score, yearly):
	return {
		"region": region,
		"activity_key": key,
		"activity_label": ACTIVITY_LABELS[key],
		"category": category,
		"score_mode": mode,
		"per_day_target": per_day,
		"points_display": display,
		"score_points": score,
		"yearly_target": yearly,
	}


def default_points():
	rows = []
	# Karachi
	rows += [
		_point("karachi", "visits", "Core Responsibility", "Monthly", "3", "2", 2, 0),
		_point("karachi", "half_day_workshop", "Core Responsibility", "Monthly", "1", "6", 6, 6),
		_point("karachi", "full_day_session", "Core Responsibility", "Monthly", "1", "6", 6, 2),
		_point("karachi", "meeting_ulama", "Core Responsibility", "Monthly", "2", "3", 3, 0),
		_point("karachi", "teachers_training_meeting", "Core Responsibility", "Monthly", "2", "3", 3, 12),
		_point("karachi", "headoffice_visit", "Core Responsibility", "Monthly", "", "2-6", 6, 1),
		_point("karachi", "academic_task", "Secondary Responsibility", "Monthly", "1", "6", 6, 0),
		_point("karachi", "other_official", "Secondary Responsibility", "Monthly", "", "2-6", 6, 0),
		_point("karachi", "enrolment", "Core Responsibility", "Yearly", "", "5", 5, 50),
		_point("karachi", "co_curricular", "Core Responsibility", "Yearly", "", "5", 5, 1),
		_point("karachi", "new_school_registration", "Core Responsibility", "Yearly", "", "5", 5, 24),
		_point("karachi", "workshop_registration", "Core Responsibility", "Yearly", "", "5", 5, 148),
		_point("karachi", "volunteers", "Core Responsibility", "Yearly", "", "5", 5, 25),
		_point("karachi", "model_school_a", "Core Responsibility", "None", "", "", 0, 6),
		_point("karachi", "model_school_b", "Core Responsibility", "None", "", "", 0, 12),
	]
	# Punjab uses the urban point weights, with its own daily target of 5.
	rows += _urban_like_points("punjab")
	rows += _urban_like_points("urban")
	rows += [
		_point("rural", "visits", "Core Responsibility", "Monthly", "2", "2", 2, 0),
		_point("rural", "half_day_workshop", "Core Responsibility", "Monthly", "1", "4", 4, 4),
		_point("rural", "full_day_session", "Core Responsibility", "Monthly", "1", "4", 4, 1),
		_point("rural", "meeting_ulama", "Core Responsibility", "Monthly", "1-2", "3", 3, 0),
		_point("rural", "teachers_training_meeting", "Core Responsibility", "Monthly", "1-2", "3", 3, 8),
		_point("rural", "headoffice_visit", "Core Responsibility", "Monthly", "", "2-4", 4, 1),
		_point("rural", "academic_task", "Secondary Responsibility", "Monthly", "1", "4", 4, 0),
		_point("rural", "other_official", "Secondary Responsibility", "Monthly", "", "2-4", 4, 0),
		_point("rural", "enrolment", "Core Responsibility", "Yearly", "", "5", 5, 10),
		_point("rural", "co_curricular", "Core Responsibility", "Yearly", "", "10", 10, 2),
		_point("rural", "new_school_registration", "Core Responsibility", "None", "", "0", 0, 0),
		_point("rural", "workshop_registration", "Core Responsibility", "Yearly", "", "5", 5, 65),
		_point("rural", "volunteers", "Core Responsibility", "Yearly", "", "5", 5, 25),
		_point("rural", "model_school_a", "Core Responsibility", "None", "", "", 0, 3),
		_point("rural", "model_school_b", "Core Responsibility", "None", "", "", 0, 6),
	]
	return rows


def _urban_like_points(region):
	return [
		_point(region, "visits", "Core Responsibility", "Monthly", "2-3", "2", 2, 0),
		_point(region, "half_day_workshop", "Core Responsibility", "Monthly", "1", "5", 5, 5),
		_point(region, "full_day_session", "Core Responsibility", "Monthly", "1", "5", 5, 2),
		_point(region, "meeting_ulama", "Core Responsibility", "Monthly", "1-2", "3", 3, 0),
		_point(region, "teachers_training_meeting", "Core Responsibility", "Monthly", "1-2", "3", 3, 10),
		_point(region, "headoffice_visit", "Core Responsibility", "Monthly", "", "2-5", 5, 1),
		_point(region, "academic_task", "Secondary Responsibility", "Monthly", "1", "5", 5, 0),
		_point(region, "other_official", "Secondary Responsibility", "Monthly", "", "2-5", 5, 0),
		_point(region, "enrolment", "Core Responsibility", "Yearly", "", "5", 5, 30),
		_point(region, "co_curricular", "Core Responsibility", "Yearly", "", "10", 10, 2),
		_point(region, "new_school_registration", "Core Responsibility", "None", "", "0", 0, 0),
		_point(region, "workshop_registration", "Core Responsibility", "Yearly", "", "5", 5, 105),
		_point(region, "volunteers", "Core Responsibility", "Yearly", "", "5", 5, 25),
		_point(region, "model_school_a", "Core Responsibility", "None", "", "", 0, 4),
		_point(region, "model_school_b", "Core Responsibility", "None", "", "", 0, 8),
	]


def default_outcomes():
	specs = {
		"karachi": {
			"enrolment": 50,
			"quiz": 1,
			"co_curricular": 1,
			"new_schools": 24,
			"workshop_registration": 148,
			"volunteers": 25,
			"model_school_a": 6,
			"model_school_b": 12,
		},
		"punjab": {
			"enrolment": 30,
			"quiz": 1,
			"co_curricular": 2,
			"new_schools": 0,
			"workshop_registration": 105,
			"volunteers": 25,
			"model_school_a": 4,
			"model_school_b": 8,
		},
		"urban": {
			"enrolment": 30,
			"quiz": 1,
			"co_curricular": 2,
			"new_schools": 0,
			"workshop_registration": 105,
			"volunteers": 25,
			"model_school_a": 4,
			"model_school_b": 8,
		},
		"rural": {
			"enrolment": 10,
			"quiz": 1,
			"co_curricular": 2,
			"new_schools": 0,
			"workshop_registration": 65,
			"volunteers": 25,
			"model_school_a": 3,
			"model_school_b": 6,
		},
	}
	rows = []
	for region, metrics in specs.items():
		for metric, yearly_min in metrics.items():
			rows.append(
				{
					"region": region,
					"metric": metric,
					"label": OUTCOME_LABELS[metric],
					"yearly_min": yearly_min,
				}
			)
	return rows


def default_policy():
	return {
		"activity_weight": 70.0,
		"outcome_weight": 30.0,
		"count_submitted_only": 1,
		"regions": [dict(row) for row in DEFAULT_REGIONS],
		"points": default_points(),
		"outcomes": default_outcomes(),
		"increments": [dict(row) for row in DEFAULT_INCREMENTS],
	}


def get_policy():
	cached = frappe.cache().get_value("sme_kpi_policy")
	if cached:
		return cached
	policy = default_policy()
	if frappe.db.exists("DocType", "SME KPI Settings"):
		try:
			doc = frappe.get_single("SME KPI Settings")
		except Exception:
			doc = None
		if doc and doc.get("points"):
			policy = {
				"activity_weight": flt(doc.activity_weight or 70),
				"outcome_weight": flt(doc.outcome_weight or 30),
				"count_submitted_only": cint(doc.count_submitted_only),
				"regions": [
					{
						"region": row.region,
						"label": row.label,
						"per_day_points": flt(row.per_day_points),
					}
					for row in doc.regions
				]
				or policy["regions"],
				"points": [
					{
						"region": row.region,
						"activity_key": row.activity_key,
						"activity_label": row.activity_label or ACTIVITY_LABELS.get(row.activity_key, row.activity_key),
						"category": row.category or "",
						"score_mode": row.score_mode or "Monthly",
						"per_day_target": row.per_day_target,
						"points_display": row.points_display,
						"score_points": flt(row.score_points),
						"yearly_target": flt(row.yearly_target),
					}
					for row in doc.points
				],
				"outcomes": [
					{
						"region": row.region,
						"metric": row.metric,
						"label": row.label or OUTCOME_LABELS.get(row.metric, row.metric),
						"yearly_min": flt(row.yearly_min),
					}
					for row in (doc.outcomes or [])
				]
				or policy["outcomes"],
				"increments": [
					{
						"label": row.label,
						"max_percent": None if row.max_percent in (None, "") else flt(row.max_percent),
						"increment": row.increment,
					}
					for row in (doc.increments or [])
				]
				or policy["increments"],
			}
	frappe.cache().set_value("sme_kpi_policy", policy)
	return policy


def region_map():
	return {row["region"]: row for row in get_policy()["regions"]}


def per_day_points(region):
	row = region_map().get(region) or region_map().get("karachi") or {}
	return flt(row.get("per_day_points") or 0)


def region_label(region):
	row = region_map().get(region) or {}
	return row.get("label") or region


def points_for(region):
	return [row for row in get_policy()["points"] if row.get("region") == region]


def outcome_targets(region):
	rows = []
	for row in get_policy()["outcomes"]:
		if row.get("region") != region:
			continue
		rows.append(
			{
				"key": row["metric"],
				"label": row.get("label") or row["metric"],
				"short_label": row.get("label") or row["metric"],
				"target": flt(row.get("yearly_min")),
				"metric": row["metric"],
			}
		)
	return rows


def increment_scale():
	return get_policy()["increments"]


def outcome_percent(region, actuals):
	pcts = []
	for cfg in outcome_targets(region):
		target = flt(cfg.get("target"))
		if not target:
			continue
		actual = flt((actuals or {}).get(cfg.get("key"), 0))
		pcts.append(min(100.0, actual / target * 100.0))
	if not pcts:
		return 0.0
	return sum(pcts) / len(pcts)


def overall_percent(activity_pct, outcome_pct):
	activity_weight, outcome_weight = weights()
	return activity_weight * flt(activity_pct) + outcome_weight * flt(outcome_pct)


def weights():
	policy = get_policy()
	activity = flt(policy.get("activity_weight") or 70) / 100.0
	outcome = flt(policy.get("outcome_weight") or 30) / 100.0
	return activity, outcome


def submitted_only():
	return bool(cint(get_policy().get("count_submitted_only")))


def numeric_points(display):
	if display in (None, "", "-"):
		return 0.0
	text = str(display).strip()
	if "-" in text and not text.startswith("-"):
		try:
			return flt(text.split("-")[-1])
		except Exception:
			return 0.0
	return flt(text)


def score_row(cfg, actual):
	mode = (cfg.get("score_mode") or "Monthly").strip()
	actual = flt(actual)
	if mode == "Monthly":
		return actual * flt(cfg.get("score_points")), None
	if mode == "Yearly":
		yearly_target = flt(cfg.get("yearly_target"))
		points = numeric_points(cfg.get("points_display"))
		if not points:
			points = flt(cfg.get("score_points"))
		if yearly_target:
			return None, min(points, (points / yearly_target) * actual)
		return None, 0.0
	return None, None


def score_actuals(region, actuals):
	monthly = 0.0
	yearly = 0.0
	lines = []
	for cfg in points_for(region):
		key = cfg["activity_key"]
		actual = flt((actuals or {}).get(key, 0))
		month_pts, year_pts = score_row(cfg, actual)
		if month_pts is not None:
			monthly += month_pts
		if year_pts is not None:
			yearly += year_pts
		earned = flt(month_pts or 0, 2)
		lines.append(
			{
				"key": key,
				"label": cfg.get("activity_label") or key,
				"metric": "kpi_visits" if key == "visits" else key,
				"actual": flt(actual, 2),
				"points": flt(cfg.get("score_points"), 2) if cfg.get("score_mode") == "Monthly" else 0.0,
				"earned": earned,
				"score_mode": cfg.get("score_mode"),
				"yearly_points": flt(year_pts, 4) if year_pts is not None else None,
			}
		)
	return flt(monthly, 2), flt(yearly, 4), lines


def yearly_points_cap(region):
	total = 0.0
	for cfg in points_for(region):
		if cfg.get("score_mode") != "Yearly":
			continue
		points = numeric_points(cfg.get("points_display")) or flt(cfg.get("score_points"))
		total += points
	return total or 25.0


def collect_actuals(from_date, to_date, staff, tokens):
	# Reuse identical counts across regional monthly-history calculations.
	now = time.monotonic()
	scope = getattr(frappe.local, "fv_location_scope", None) or {}
	key = (
		str(from_date),
		str(to_date),
		staff or "",
		tuple(sorted({str(t).lower() for t in (tokens or []) if t})),
		submitted_only(),
		scope.get("province"),
		scope.get("city"),
	)
	cache = getattr(frappe.local, "sme_kpi_actuals_cache", None)
	if cache is None:
		cache = {}
		frappe.local.sme_kpi_actuals_cache = cache
	hit = cache.get(key)
	if hit and now - hit[0] < 5:
		return dict(hit[1])
	result = _collect_actuals(from_date, to_date, staff, tokens)
	if len(cache) > 200:
		cache.clear()
	cache[key] = (now, dict(result))
	return result


def _collect_actuals(from_date, to_date, staff, tokens):
	from tif_customization.tif_customization.field_visit_permissions import staff_match_sql, visit_day_sql
	from tif_customization.tif_customization.page.smes_target_base___k.smes_target_base___k import (
		_count_actuals,
	)

	actuals = _count_actuals(
		from_date,
		to_date,
		staff,
		staff_tokens=tokens,
		submitted_only=submitted_only(),
	)
	actuals["enrolment"] = _child_count("Field Visit Enrolment Participant", from_date, to_date, tokens)
	actuals["volunteers"] = _child_count("Field Visit Volunteer", from_date, to_date, tokens)
	workshop_children = _child_count("Field Visit Workshop Attendee", from_date, to_date, tokens)
	from tif_customization.tif_customization.page.sme_kpi_details.sme_kpi_details import (
		ONBOARDED_SCHOOL_SQL,
		_distinct_schools,
		_registered_model_split,
		_training_participants,
		_visit_count,
	)

	actuals["workshop_registration"] = max(
		workshop_children,
		flt(actuals.get("workshop_registration") or 0),
		flt(_training_participants(from_date, to_date, tokens)),
	)
	actuals["new_schools"] = _distinct_schools(from_date, to_date, tokens, ONBOARDED_SCHOOL_SQL)
	actuals["new_school_registration"] = actuals["new_schools"]
	models = _registered_model_split(from_date, to_date, tokens)
	actuals["model_school_a"] = models["model_a"]
	actuals["model_school_b"] = models["model_b"]
	actuals["model_school_c"] = models["model_c"]
	actuals["co_curricular"] = _visit_count(
		from_date, to_date, tokens, "fv.type = 'Co-curricular Activity'"
	)
	return actuals


def with_yearly_actuals(actuals, yearly_actuals, region=None):
	"""Use fiscal-year-to-date counts for yearly outcome rows."""
	result = dict(actuals or {})
	keys = set()
	for cfg in get_policy()["points"]:
		if region and cfg.get("region") != region:
			continue
		if (cfg.get("score_mode") or "Monthly").strip() != "Monthly":
			keys.add(cfg.get("activity_key"))
	for key in keys:
		if key in (yearly_actuals or {}):
			result[key] = yearly_actuals[key]
	return result


def _child_count(doctype, from_date, to_date, tokens):
	if not frappe.db.exists("DocType", doctype):
		return 0
	from tif_customization.tif_customization.field_visit_permissions import staff_match_sql, visit_day_sql

	visit_day = visit_day_sql("fv")
	params = {"from_date": from_date, "to_date": to_date}
	staff_sql = "1=1"
	if tokens:
		params["staff_tokens"] = tuple(t.lower() for t in tokens) or ("__none__",)
		from tif_customization.tif_customization.sme_kpi_attribution import kpi_staff_match_sql

		staff_sql = kpi_staff_match_sql(tokens, "fv", "staff_tokens")
	ds = "fv.docstatus = 1" if submitted_only() else "fv.docstatus < 2"
	return cint(
		frappe.db.sql(
			f"""
			SELECT COUNT(*)
			FROM `tab{doctype}` c
			INNER JOIN `tabField Visit` fv ON fv.name = c.parent
			WHERE {ds}
			  AND {visit_day} BETWEEN %(from_date)s AND %(to_date)s
			  AND {staff_sql}
			""",
			params,
		)[0][0]
		or 0
	)


def resolve_working_days(filters, from_date, to_date, employee=None):
	override = cint((filters or {}).get("working_days") or 0)
	if override:
		return override
	from tif_customization.tif_customization.page.sme_kpi_details.sme_kpi_details import _working_days_info

	return cint(_working_days_info(from_date, to_date, employee).get("working_days") or 0)


def resolve_staff_days(filters, from_date, to_date, staff):
	"""Working days, explanation and departed flag for one summary row."""
	from tif_customization.tif_customization.sme_kpi_calendar import (
		is_departed,
		kpi_employee,
		working_days_info,
		working_days_note,
	)

	employee = kpi_employee(staff.get("employee"), staff.get("employee_name"), staff.get("user_id"))
	departed = is_departed(employee)
	override = cint((filters or {}).get("working_days") or 0)
	if override:
		return override, "Set in the Working Days filter", departed
	info = working_days_info(from_date, to_date, employee)
	return cint(info["working_days"]), working_days_note(info), departed


def averaged_rows(rows):
	"""Rows counted in average percentages: those with a target, skipping departed staff with no points."""
	kept = [
		row
		for row in rows
		if flt(row.get("total_points")) and not (row.get("departed") and not flt(row.get("earned_points")))
	]
	return kept or list(rows)


def weights_percent():
	activity, outcome = weights()
	return {"activity": flt(activity * 100, 2), "outcome": flt(outcome * 100, 2)}


def ensure_settings():
	"""Create SME KPI Settings and fill policy defaults when the tables are empty."""
	if not frappe.db.exists("DocType", "SME KPI Settings"):
		return
	doc = frappe.get_single("SME KPI Settings")
	changed = False
	if not doc.policy_note:
		doc.policy_note = POLICY_NOTE
		changed = True
	if not doc.activity_weight:
		doc.activity_weight = 70
		changed = True
	if not doc.outcome_weight:
		doc.outcome_weight = 30
		changed = True
	if doc.count_submitted_only is None:
		doc.count_submitted_only = 1
		changed = True
	if not doc.regions:
		for row in DEFAULT_REGIONS:
			doc.append("regions", row)
		changed = True
	if not doc.points:
		for row in default_points():
			doc.append("points", row)
		changed = True
	if not doc.outcomes:
		for row in default_outcomes():
			doc.append("outcomes", row)
		changed = True
	if not doc.increments:
		for row in DEFAULT_INCREMENTS:
			doc.append("increments", row)
		changed = True
	if changed:
		doc.flags.ignore_permissions = True
		doc.save()
	_remove_workspace_link()
	frappe.cache().delete_value("sme_kpi_policy")


def _remove_workspace_link():
	"""Keep SME KPI Settings off the Reports workspace."""
	if not frappe.db.exists("Workspace", "Reports"):
		return
	workspace = frappe.get_doc("Workspace", "Reports")
	links = []
	removed = False
	for link in workspace.links:
		if link.link_to == "SME KPI Settings":
			removed = True
			continue
		links.append(
			{
				"type": link.type,
				"label": link.label,
				"link_type": link.link_type,
				"link_to": link.link_to,
				"hidden": link.hidden,
				"onboard": link.onboard,
				"is_query_report": link.is_query_report,
				"link_count": link.link_count,
			}
		)
	if not removed:
		return
	workspace.set("links", [])
	for link in links:
		workspace.append("links", link)
	for link in workspace.links:
		if link.type == "Card Break" and link.label == "SME":
			link.link_count = sum(
				1
				for item in workspace.links
				if item.type == "Link"
				and item.link_to in {
					"sme-kpi-details",
					"sme-summary-report-copy",
					"supervisor-target-ba",
				}
			)
	workspace.flags.ignore_permissions = True
	workspace.save()


@frappe.whitelist()
def load_policy_defaults():
	frappe.only_for(("System Manager", "HR Manager"))
	doc = frappe.get_single("SME KPI Settings")
	doc.policy_note = POLICY_NOTE
	doc.activity_weight = 70
	doc.outcome_weight = 30
	doc.count_submitted_only = 1
	doc.set("regions", [])
	doc.set("points", [])
	doc.set("outcomes", [])
	doc.set("increments", [])
	for row in DEFAULT_REGIONS:
		doc.append("regions", row)
	for row in default_points():
		doc.append("points", row)
	for row in default_outcomes():
		doc.append("outcomes", row)
	for row in DEFAULT_INCREMENTS:
		doc.append("increments", row)
	doc.save()
	frappe.cache().delete_value("sme_kpi_policy")
	return {"ok": 1}
