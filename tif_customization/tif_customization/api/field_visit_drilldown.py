# Copyright (c) 2026, TIF Customization and contributors
# License: MIT
"""List the Field Visits behind a report number (click-through)."""

from __future__ import annotations

import json
import re

import frappe
from frappe import _
from frappe.utils import cint, cstr, getdate

from tif_customization.tif_customization.field_visit_permissions import (
	apply_team_scope_to_conditions,
	expand_staff_tokens,
	staff_match_sql,
	visit_day_sql,
)
from tif_customization.tif_customization.model_school import department_count_sql

METRIC_LABELS = {
	"visits": _("Total Field Visits"),
	"kpi_visits": _("KPI Visits"),
	"kpi_visits_other": _("Other KPI Visits"),
	"all": _("Total Field Visits"),
	"total": _("Total Field Visits"),
	"marketing": _("Marketing Visits"),
	"monitoring": _("Monitoring (M&E) Visits"),
	"me": _("M&E Visits"),
	"meeting": _("Meetings"),
	"training": _("Workshop Conducted through SME (Onsite)"),
	"workshop_arranged": _("Workshop Arranged"),
	"workshop_conducted": _("Workshop Conducted through SME (Onsite)"),
	"academic": _("Academic / Other"),
	"other": _("Other Visits"),
	"followup": _("Follow up Visits"),
	"followup_other": _("Followup & Other Visits"),
	"followup_and_other": _("Followup & Other Visits"),
	"new": _("New School Visits"),
	"me_active": _("M&E Active"),
	"me_inactive": _("M&E Inactive"),
	"grand_total": _("Grand Total (Marketing + Meetings + M&E)"),
	"half_day_workshop": _("Half Day Workshop"),
	"full_day_session": _("Full Day Session"),
	"meeting_ulama": _("Meeting / Ulama and Educationist"),
	"teachers_training_meeting": _("Teachers Training Meeting"),
	"headoffice_visit": _("Head office / Regional / Out of station"),
	"academic_task": _("Academic Task (Content Development)"),
	"other_official": _("Other Official Tasks"),
	"co_curricular": _("Staff Activity / Exhibition / Demo Class"),
	"quiz": _("Quiz Arranged"),
	"new_school_registration": _("New Active Registered School"),
	"new_schools": _("New Active Registered School"),
	"new_school": _("New Active Registered School"),
	"active_schools": _("Active Schools"),
	"workshop_registration": _("Workshop Participants"),
	"online_participants": _("Online Workshop Participants SME"),
	"online_workshop": _("Online Workshop"),
	"enrolment": _("Enrollment of Participants in Online Course through SME"),
	"volunteers": _("Volunteers enrolled through SME"),
	"schools": _("Training visits (schools attended)"),
	"participants": _("Training visits (participants)"),
	"school_visits": _("School Visits"),
	"school_visit": _("School Visits"),
	"visited_days": _("Distinct visit days (Marketing / Meeting / M&E / Training)"),
	"model_school_a": _("Model School A"),
	"model_school_b": _("Model School B"),
	"model_school_c": _("Model School C"),
	"model_school_0": _("Model 0 (No Program Selected)"),
	"model_0": _("Model 0 (No Program Selected)"),
	"inactive_schools": _("Inactive Schools"),
	"total_schools": _("Total Schools"),
	"model_a": _("Model A (3 departments)"),
	"model_b": _("Model B (2 departments)"),
	"model_c": _("Model C (1 department or not affiliated)"),
}

TYPE_TO_METRIC = {
	"Marketing": "marketing",
	"Visits": "marketing",
	"M&E": "me",
	"Meeting": "meeting",
	"Training": "training",
	"Workshop": "training",
	"Workshop Conducted": "training",
	"Workshop Arranged": "training",
	"Academic / Other Official Tasks": "academic",
	"Academic Task": "academic_task",
	"Other Official Tasks": "other_official",
	"Co-curricular Activity": "co_curricular",
	"Quiz Arranged": "quiz",
	"Other": "other",
}


def _parse(filters):
	if isinstance(filters, str):
		try:
			return json.loads(filters) or {}
		except Exception:
			return {}
	return filters or {}


def _supervisor_team_tokens(supervisor: str) -> list[str]:
	"""Match tokens for Field Officers under a supervisor (plus the supervisor)."""
	supervisor = (supervisor or "").strip()
	if not supervisor:
		return []
	from tif_customization.tif_customization.doctype.field_officer.field_officer import (
		get_field_supervisor_subordinate_employees,
		resolve_supervisor_field_officer,
	)

	emp_ids = set(get_field_supervisor_subordinate_employees(supervisor) or [])
	supervisor_fo = resolve_supervisor_field_officer(supervisor)
	if supervisor_fo:
		sup_emp = frappe.db.get_value("Field Officer", supervisor_fo, "employee")
		if sup_emp:
			emp_ids.add(sup_emp)

	tokens: set[str] = set()
	for emp_id in emp_ids:
		if not emp_id:
			continue
		tokens.update(expand_staff_tokens(emp_id))
		row = frappe.db.get_value(
			"Employee", emp_id, ["employee_name", "user_id"], as_dict=True
		)
		if not row:
			continue
		if row.employee_name:
			tokens.update(expand_staff_tokens(row.employee_name))
		if row.user_id:
			tokens.update(expand_staff_tokens(row.user_id))
	return [t for t in tokens if t]


def _school_visit_sql(alias: str) -> str:
	"""Marketing + follow-up Visits + M&E. Same set as Total School Visit."""
	a = alias
	return (
		f"{a}.type = 'Marketing'"
		f" OR ({a}.type = 'Visits' AND IFNULL({a}.marketing_visit_category, '') != 'New')"
		f" OR {a}.type = 'M&E'"
	)


def _number_of_school_sql(alias: str) -> str:
	"""Follow-up Visits + New School visits. Same set as the Number of School card."""
	a = alias
	return (
		f"{a}.type = 'Visits'"
		f" OR {a}.type = 'Registration of New Schools'"
		f" OR ({a}.type = 'Marketing' AND IFNULL({a}.marketing_visit_category, '') = 'New')"
	)


def _yes_field_sql(field: str, alias: str = "fv") -> str:
	return f"LOWER(TRIM(IFNULL({alias}.{field},''))) IN ('1','yes','true','y')"


def school_field_visit_type_sql(alias: str = "fv") -> str:
	"""Field-staff school visits only (not meetings / HO / academic / admin)."""
	a = alias
	return f"""{a}.type IN (
		'Marketing',
		'Visits',
		'M&E',
		'Registration of New Schools'
	)"""


def registered_school_sql(alias: str = "fv") -> str:
	"""School where any book, workshop, or program is running on the visit."""
	a = alias
	yes = lambda f: _yes_field_sql(f, a)
	return f"""(
		IFNULL({a}.me_mqh_book_status, '') != ''
		OR {yes("qps_mqh_books")}
		OR {yes("qps_mqh_teachers_guides")}
		OR {yes("mt_mqh_sample_provided")}
		OR {yes("tps_noorani_qaida")}
		OR {yes("tps_noorani_qaida_guide")}
		OR {yes("tps_noorani_qaida_workbook_khi")}
		OR {a}.type IN (
			'Workshop Conducted', 'Workshop', 'Workshop Arranged',
			'Training', 'Teachers Training Meeting'
		)
		OR {yes("me_teachers_training_session")}
		OR {yes("qps_onsite_training")}
		OR {yes("qps_online_training")}
		OR {yes("tps_1_day_tajweed_females")}
		OR {yes("tps_ttc_tajweed_khi")}
		OR {yes("tps_tajweed_customize")}
		OR {yes("tps_tajweed_workshop_kids_khi")}
		OR {yes("cee_one_day_workshop")}
		OR IFNULL({a}.qps_affiliated, '') LIKE 'Yes%%'
		OR IFNULL({a}.tps_affiliated, '') LIKE 'Yes%%'
		OR IFNULL({a}.cee_affiliated, '') LIKE 'Yes%%'
		OR {yes("qps_registration_lms")}
		OR {yes("qps_50_days_syllabus")}
		OR {yes("qps_mqh_quiz")}
		OR {yes("cee_elp")}
		OR {yes("cee_tecc_foundation")}
		OR {yes("cee_tecc_professional")}
	)"""


# Activity types that earn points on their own monthly SME KPI row.
KPI_OWN_ROW_TYPES = (
	"Training",
	"Workshop",
	"Workshop Conducted",
	"Workshop Arranged",
	"Meeting",
	"Meeting with Ulama and Educationist",
	"Teachers Training Meeting",
	"Headoffice/ Regional Office/ Out of Station Visit",
	"Academic Task",
	"Academic",
	"Academic / Other Official Tasks",
	"Other Official Tasks",
	"Internal Meeting",
)


def kpi_visits_sql(alias: str = "fv") -> str:
	"""Visits scored on the SME KPI Visits row. Activities with their own row are not counted twice."""
	types = ", ".join(f"'{t}'" for t in KPI_OWN_ROW_TYPES)
	return f"IFNULL({alias}.type, '') NOT IN ({types})"


def _metric_condition(metric: str, alias: str = "fv") -> str:
	a = alias
	m = (metric or "visits").strip().lower()
	if m == "kpi_visits":
		return kpi_visits_sql(a)
	if m == "kpi_visits_other":
		return f"({kpi_visits_sql(a)}) AND NOT IFNULL(({school_field_visit_type_sql(a)}), 0)"
	if m in ("visits", "all", "total"):
		return "1=1"
	if m == "visited_days":
		# Keep in sync with sme_summary_report_copy.SUMMARY_TYPES
		return (
			f"{a}.type IN ("
			"'Marketing', 'Visits', 'Registration of New Schools', 'Meeting', 'Internal Meeting', "
			"'M&E', 'Training', 'Workshop', 'Workshop Conducted', 'Workshop Arranged', "
			"'Meeting with Ulama and Educationist', 'Teachers Training Meeting', "
			"'Academic Task', 'Academic / Other Official Tasks', 'Other Official Tasks', "
			"'Headoffice/ Regional Office/ Out of Station Visit', 'Co-curricular Activity', 'Quiz Arranged'"
			")"
		)
	if m in ("school_visits", "school_visit"):
		return f"{a}.type IN ('Marketing', 'Visits', 'M&E')"
	if m == "marketing":
		return f"""(
			{a}.type = 'Marketing'
			OR {a}.type = 'Registration of New Schools'
			OR ({a}.type = 'Visits' AND IFNULL({a}.marketing_visit_category, '') = 'New')
		)"""
	if m in ("me", "monitoring"):
		return f"{a}.type = 'M&E'"
	if m == "meeting":
		return f"{a}.type IN ('Meeting', 'Meeting with Ulama and Educationist')"
	if m == "workshop_arranged":
		return f"{a}.type = 'Workshop Arranged'"
	if m == "workshop_conducted":
		return f"{a}.type IN ('Workshop Conducted', 'Workshop')"
	if m == "training":
		return f"{a}.type IN ('Training', 'Workshop', 'Workshop Conducted', 'Workshop Arranged')"
	if m == "half_day_workshop":
		return f"""{a}.type IN ('Training', 'Workshop', 'Workshop Conducted', 'Workshop Arranged') AND LOWER(IFNULL({a}.training_session_category,'')) LIKE '%%half%%'"""
	if m == "full_day_session":
		return f"""{a}.type IN ('Training', 'Workshop', 'Workshop Conducted', 'Workshop Arranged') AND LOWER(IFNULL({a}.training_session_category,'')) NOT LIKE '%%half%%'"""
	if m == "academic_task":
		return f"{a}.type IN ('Academic Task', 'Academic', 'Academic / Other Official Tasks')"
	if m == "other_official":
		# Other Official Tasks KPI includes Internal Meetings.
		return f"{a}.type IN ('Other Official Tasks', 'Internal Meeting')"
	if m in ("academic",):
		return f"{a}.type IN ('Academic Task', 'Academic', 'Other Official Tasks', 'Academic / Other Official Tasks', 'Other')"
	if m == "other":
		return f"{a}.type NOT IN ('Marketing', 'Visits', 'M&E', 'Training', 'Meeting')"
	if m == "followup":
		return f"{a}.type = 'Visits' AND IFNULL({a}.marketing_visit_category, '') != 'New'"
	if m in ("followup_other", "followup_and_other"):
		return f"""(
			{a}.type = 'Marketing'
			OR ({a}.type = 'Visits' AND IFNULL({a}.marketing_visit_category, '') != 'New')
		)"""
	if m == "new" or m == "new_school_registration":
		return f"""(
			{a}.type = 'Registration of New Schools'
			OR ({a}.type IN ('Marketing', 'Visits') AND {a}.marketing_visit_category = 'New')
		)"""
	named = _has_named_school_sql(a)
	if m in ("new_schools", "new_school"):
		# New + active: Registration / New visits where books, workshops or programs are running.
		return f"""(
			{a}.type = 'Registration of New Schools'
			OR ({a}.type IN ('Marketing', 'Visits') AND IFNULL({a}.marketing_visit_category, '') = 'New')
		) AND ({registered_school_sql(a)}) AND ({named})"""
	if m == "active_schools":
		# Schools with any book / workshop / program running.
		return f"({registered_school_sql(a)}) AND ({named})"
	if m in ("model_school_0", "model_0"):
		# Field-staff school visits only: school name + no program (exclude meetings / admin).
		return (
			f"NOT ({registered_school_sql(a)}) AND ({named})"
			f" AND ({school_field_visit_type_sql(a)})"
		)
	if m == "inactive_schools":
		# Explicitly marked Inactive on the visit (activity or school/book status).
		# Not the same as Model 0 (no program selected).
		inactive_status = f"""(
			LOWER(REPLACE(REPLACE(IFNULL({a}.me_activity_status, ''), '-', ' '), '  ', ' '))
				IN ('inactive', 'in active')
			OR LOWER(REPLACE(REPLACE(IFNULL({a}.me_mqh_book_status, ''), '-', ' '), '  ', ' '))
				IN ('inactive', 'in active')
		)"""
		return (
			f"({named}) AND ({school_field_visit_type_sql(a)}) AND ({inactive_status})"
		)
	if m == "total_schools":
		# Same school set as Total Schools by Province:
		# Active ∪ Active New ∪ Model 0 (named schools; no double-count at school level).
		return f"""({named}) AND (
			({registered_school_sql(a)})
			OR (
				NOT ({registered_school_sql(a)})
				AND ({school_field_visit_type_sql(a)})
			)
			OR (
				{a}.type = 'Registration of New Schools'
				OR ({a}.type IN ('Marketing', 'Visits') AND IFNULL({a}.marketing_visit_category, '') = 'New')
			)
		)"""
	if m == "online_workshop":
		return f"""{a}.type IN ('Workshop Conducted', 'Workshop', 'Workshop Arranged', 'Training')
			AND LOWER(IFNULL({a}.training_mode, '')) LIKE '%%online%%'"""
	if m == "online_participants":
		return f"""{a}.type IN ('Workshop Conducted', 'Workshop', 'Workshop Arranged', 'Training')
			AND LOWER(IFNULL({a}.training_mode, '')) LIKE '%%online%%'"""
	if m == "model_school_a":
		return f"({registered_school_sql(a)}) AND {department_count_sql(a)} >= 3 AND ({named})"
	if m == "model_school_b":
		return f"({registered_school_sql(a)}) AND {department_count_sql(a)} = 2 AND ({named})"
	if m == "model_school_c":
		return f"({registered_school_sql(a)}) AND {department_count_sql(a)} <= 1 AND ({named})"
	if m == "model_a":
		return f"({_number_of_school_sql(a)}) AND {department_count_sql(a)} >= 3"
	if m == "model_b":
		return f"({_number_of_school_sql(a)}) AND {department_count_sql(a)} = 2"
	if m == "model_c":
		return f"({_number_of_school_sql(a)}) AND {department_count_sql(a)} <= 1"
	if m == "me_active":
		return f"""{a}.type = 'M&E' AND LOWER(REPLACE(REPLACE(IFNULL({a}.me_activity_status,''),'-',' '),'  ',' ')) = 'active'"""
	if m == "me_inactive":
		return f"""{a}.type = 'M&E' AND LOWER(REPLACE(REPLACE(IFNULL({a}.me_activity_status,''),'-',' '),'  ',' ')) IN ('inactive', 'in active')"""
	if m == "grand_total":
		return f"{a}.type IN ('Marketing', 'Visits', 'Meeting', 'M&E')"
	if m == "workshop_registration":
		return f"{a}.type IN ('Workshop Conducted', 'Workshop')"
	if m in ("schools", "participants"):
		return f"{a}.type IN ('Training', 'Workshop', 'Workshop Conducted', 'Workshop Arranged', 'Teachers Training Meeting')"
	if m == "enrolment":
		return f"""EXISTS (
			SELECT 1 FROM `tabField Visit Enrolment Participant` ep
			WHERE ep.parent = {a}.name
		)"""
	if m == "volunteers":
		return f"""EXISTS (
			SELECT 1 FROM `tabField Visit Volunteer` vv
			WHERE vv.parent = {a}.name
		)"""
	if m == "meeting_ulama":
		return f"""(
			{a}.type IN ('Meeting', 'Meeting with Ulama and Educationist')
			OR ({a}.type IN ('Marketing', 'Visits') AND (
				LOWER(IFNULL({a}.meeting_with,'')) LIKE '%%ulama%%'
				OR LOWER(IFNULL({a}.meeting_with,'')) LIKE '%%educationist%%'
				OR LOWER(IFNULL({a}.designation,'')) LIKE '%%ulama%%'
			))
		)"""
	if m == "teachers_training_meeting":
		return f"""(
			{a}.type = 'Teachers Training Meeting'
			OR ({a}.type = 'M&E' AND {_yes_field_sql("me_teachers_training_session", a)})
		)"""
	if m == "headoffice_visit":
		return f"""(
			{a}.type = 'Headoffice/ Regional Office/ Out of Station Visit'
			OR LOWER(IFNULL({a}.reference,'')) LIKE '%%head%%office%%'
			OR LOWER(IFNULL({a}.reference,'')) LIKE '%%regional office%%'
			OR LOWER(IFNULL({a}.reference,'')) LIKE '%%out of station%%'
			OR LOWER(IFNULL({a}.me_new_school_address,'')) LIKE '%%head%%office%%'
		)"""
	if m == "quiz":
		return f"{a}.type = 'Quiz Arranged'"
	if m == "co_curricular":
		return f"{a}.type = 'Co-curricular Activity'"
	return "1=0"


def _kpi_staff_tokens(staff):
	from tif_customization.tif_customization.page.smes_target_base___k.smes_target_base___k import (
		_resolve_field_officer,
		_staff_match_tokens,
	)

	officer = _resolve_field_officer(staff)
	tokens = set(_staff_match_tokens(staff, officer))
	if officer and officer.get("officer"):
		employee = frappe.db.get_value("Field Officer", officer.get("officer"), "employee")
		if employee:
			tokens.update(expand_staff_tokens(employee))
	return sorted(t for t in tokens if t)


def get_visit_type_breakdown(
	from_date, to_date, staff="", submitted_only=False, sme_kpi=False, staff_tokens=None
):
	"""Counts of every Field Visit type in the date range (no 500-row cap)."""
	visit_day = visit_day_sql("fv")
	ds = "fv.docstatus = 1" if submitted_only else "fv.docstatus < 2"
	conditions = [
		ds,
		f"{visit_day} BETWEEN %(from_date)s AND %(to_date)s",
	]
	params = {"from_date": from_date, "to_date": to_date}
	apply_team_scope_to_conditions(conditions, params, alias="fv")
	staff = (staff or "").strip()
	if staff:
		tokens = list(staff_tokens) if staff_tokens else (
			_kpi_staff_tokens(staff) if sme_kpi else expand_staff_tokens(staff)
		)
		params["staff_tokens"] = tuple(t.lower() for t in tokens) or ("__none__",)
		if sme_kpi:
			from tif_customization.tif_customization.sme_kpi_attribution import kpi_staff_match_sql

			conditions.append(kpi_staff_match_sql(tokens, "fv", "staff_tokens"))
		else:
			conditions.append(staff_match_sql("fv", "staff_tokens"))

	where_sql = " AND ".join(f"({c})" for c in conditions)
	rows = frappe.db.sql(
		f"""
		SELECT IFNULL(NULLIF(TRIM(fv.type), ''), 'Other') AS type, COUNT(*) AS count
		FROM `tabField Visit` fv
		WHERE {where_sql}
		GROUP BY 1
		ORDER BY count DESC, type
		""",
		params,
		as_dict=True,
	)
	breakdown = []
	total = 0
	for r in rows:
		total += cint(r.count)
		breakdown.append(
			{
				"type": r.type,
				"count": cint(r.count),
				"metric": TYPE_TO_METRIC.get(r.type, "other"),
			}
		)
	return {"total": total, "breakdown": breakdown}


def _strip_pending_school_opening(text: str) -> str:
	"""Remove auto note: Pending school (School Opening SOA-…): name."""
	if not text:
		return ""
	text = str(text).replace("\r", "\n")
	# Whole lines that are only the pending-school note
	lines = []
	for line in text.split("\n"):
		stripped = line.strip()
		if re.match(r"(?i)^pending\s+school\s*\(school\s+opening", stripped):
			continue
		if re.match(r"(?i)^pending\s+school\b", stripped) and "school opening" in stripped.lower():
			continue
		lines.append(line)
	text = "\n".join(lines)
	# Inline prefix before the real officer notes
	text = re.sub(
		r"(?i)pending\s+school\s*\(school\s+opening[^)]*\):\s*[^\n|;]*[\n|;]?\s*",
		"",
		text,
	)
	return " ".join(text.split()).strip(" |;")


PROGRAM_SERVICE_LABELS = (
	("qps_mqh_books", "MQH Books"),
	("qps_mqh_teachers_guides", "MQH Teachers Guides"),
	("qps_onsite_training", "Onsite Training"),
	("qps_online_training", "Online Training"),
	("qps_registration_lms", "LMS Registration"),
	("qps_50_days_syllabus", "50 Days MQH Syllabus"),
	("qps_mqh_quiz", "MQH Quiz"),
	("tps_noorani_qaida", "Noorani Qaida"),
	("tps_noorani_qaida_guide", "Noorani Qaida Guide"),
	("tps_noorani_qaida_workbook_khi", "Noorani Qaida Workbook"),
	("tps_1_day_tajweed_females", "1 Day Tajweed (Females)"),
	("tps_ttc_tajweed_khi", "TTC Tajweed"),
	("tps_tajweed_customize", "Tajweed Customize"),
	("tps_tajweed_workshop_kids_khi", "Tajweed Workshop Kids"),
	("cee_elp", "ELP"),
	("cee_tecc_foundation", "TECC Foundation"),
	("cee_tecc_professional", "TECC Professional"),
	("cee_one_day_workshop", "One Day Workshop"),
)

VISIT_REMARKS_EXTRA_SELECT = """
	fv.me_mqh_book_status,
	fv.me_mqh_book_version,
	fv.me_mqh_book_part,
	fv.me_teachers_training_session,
	fv.mt_mqh_sample_provided,
	fv.training_session_category,
	fv.training_workshop_topic,
	fv.training_no_of_participants,
	fv.qps_affiliated,
	fv.tps_affiliated,
	fv.cee_affiliated,
	fv.qps_mqh_books,
	fv.qps_mqh_teachers_guides,
	fv.qps_onsite_training,
	fv.qps_online_training,
	fv.qps_registration_lms,
	fv.qps_50_days_syllabus,
	fv.qps_mqh_quiz,
	fv.tps_noorani_qaida,
	fv.tps_noorani_qaida_guide,
	fv.tps_noorani_qaida_workbook_khi,
	fv.tps_1_day_tajweed_females,
	fv.tps_ttc_tajweed_khi,
	fv.tps_tajweed_customize,
	fv.tps_tajweed_workshop_kids_khi,
	fv.cee_elp,
	fv.cee_tecc_foundation,
	fv.cee_tecc_professional,
	fv.cee_one_day_workshop
"""


def _yes(value) -> bool:
	return str(value or "").strip().lower() in ("1", "yes", "true", "y")


def _clean(value) -> str:
	return " ".join(str(value or "").replace("\r", "\n").split()).strip()


def _books_heading(row) -> str:
	bits = []
	status = _clean(row.get("me_mqh_book_status"))
	version = _clean(row.get("me_mqh_book_version"))
	parts = _clean(row.get("me_mqh_book_part")).replace(" ; ", "; ")
	if status:
		bits.append(status)
	if version:
		bits.append(version)
	if parts:
		bits.append(parts)
	if _yes(row.get("qps_mqh_books")):
		bits.append("MQH Books marked Yes")
	if _yes(row.get("qps_mqh_teachers_guides")):
		bits.append("MQH Teachers Guides Yes")
	if _yes(row.get("mt_mqh_sample_provided")):
		bits.append("Mutalae Quran sample provided")
	if _yes(row.get("tps_noorani_qaida")):
		bits.append("Noorani Qaida")
	if _yes(row.get("tps_noorani_qaida_workbook_khi")):
		bits.append("Noorani Qaida Workbook")
	return " · ".join(bits)


def _workshop_heading(row) -> str:
	bits = []
	vtype = _clean(row.get("type"))
	workshop_types = {
		"Workshop Conducted",
		"Workshop",
		"Workshop Arranged",
		"Training",
		"Teachers Training Meeting",
	}
	if vtype == "Workshop Conducted":
		bits.append("Conducted")
	elif vtype in workshop_types:
		bits.append(vtype)
	cat = _clean(row.get("training_session_category"))
	if cat:
		bits.append(cat)
	topic = _clean(row.get("training_workshop_topic"))
	if topic:
		bits.append(topic)
	teachers = _clean(row.get("me_teachers_training_session"))
	if teachers in ("1", "Yes", "yes"):
		bits.append("Teachers training Yes")
	elif teachers in ("No", "no"):
		bits.append("Teachers training No")
	if _yes(row.get("qps_onsite_training")):
		bits.append("Onsite Training Yes")
	if _yes(row.get("qps_online_training")):
		bits.append("Online Training Yes")
	participants = row.get("training_no_of_participants")
	if participants not in (None, "", 0, "0") and (vtype in workshop_types or bits):
		bits.append(f"Participants {participants}")
	return " · ".join(bits)


def _program_heading(row) -> str:
	bits = []
	for key, label in (
		("qps_affiliated", "QPS"),
		("tps_affiliated", "TPS"),
		("cee_affiliated", "CEE"),
	):
		aff = _clean(row.get(key))
		if aff and aff.lower().startswith("yes"):
			bits.append(f"{label}: {aff}")
	marked = []
	for field, label in PROGRAM_SERVICE_LABELS:
		if field in (
			"qps_mqh_books",
			"qps_mqh_teachers_guides",
			"qps_onsite_training",
			"qps_online_training",
			"tps_noorani_qaida",
			"tps_noorani_qaida_workbook_khi",
		):
			# Already covered under Books / Workshop headings.
			continue
		if _yes(row.get(field)):
			marked.append(label)
	if marked:
		bits.append("; ".join(marked))
	return " · ".join(bits)


def _me_norm(value) -> str:
	raw = (value or "").strip().lower().replace("-", " ").replace("_", " ")
	raw = " ".join(raw.split())
	if raw == "active":
		return "active"
	if raw in ("inactive", "in active"):
		return "inactive"
	return ""


def _me_status_note(row) -> tuple[str, str]:
	"""Active / In-Active plus why.

	Book status (Mutalae Quran) is filled more often than Active / Inactive.
	A blank activity field used to be shown as In-Active even when the school status was Active.
	"""
	activity = _me_norm(row.get("me_activity_status"))
	book = _me_norm(row.get("me_mqh_book_status"))
	reason = _clean(row.get("me_inactive_reasons") or row.get("me_reason_of_above"))
	if book == "active" or (activity == "active" and book != "inactive"):
		if activity == "inactive" and book == "active":
			note = "Activity status says In-Active, but school status is Active"
			if reason:
				note = f"{note}. Reason entered: {reason}"
			return "Active", note
		return "Active", ""
	if book == "inactive" or activity == "inactive":
		why = reason or "Reason not entered on the Field Visit"
		if activity == "active" and book == "inactive":
			why = f"School status is In-Active while activity status is Active. {why}"
		return "In-Active", why
	return "Status not filled", "Active / Inactive was left blank, so this visit is not counted as In-Active"


def _type_task_label(row) -> str:
	"""Human Type / Task cell: report-card style name plus category/task detail."""
	vtype = cstr(row.get("type") or "").strip() or "Other"
	mvc = _clean(row.get("marketing_visit_category"))

	# Field Visit stores type as "Visits" / "Marketing" — show card names instead.
	if vtype in ("Visits", "Marketing") or vtype == "Registration of New Schools":
		if vtype == "Registration of New Schools":
			return "Marketing Visit · Registration of New Schools"
		is_new = (mvc or "").strip().lower() == "new" or vtype == "Marketing"
		if is_new:
			return f"Marketing Visit · {mvc or 'New'}"
		if mvc:
			return f"Follow up Visit · {mvc}"
		return "Follow up Visit" if vtype == "Visits" else "Marketing Visit"

	if vtype == "Academic Task":
		detail = _clean(row.get("ot_academic_task_other"))
		return f"Academic Task · {detail}" if detail else "Academic Task"

	if vtype == "Other Official Tasks":
		detail = _clean(row.get("ot_other_official_task_detail"))
		return f"Other Official Tasks · {detail}" if detail else "Other Official Tasks"

	if vtype == "M&E":
		status, _why = _me_status_note(row)
		if status and status not in ("Status not filled",):
			return f"Monitoring Visit (M&E) · {status}"
		return "Monitoring Visit (M&E)"

	workshop_types = {
		"Workshop Conducted",
		"Workshop",
		"Workshop Arranged",
		"Training",
		"Teachers Training Meeting",
	}
	if vtype in workshop_types:
		detail = _workshop_heading(row)
		pretty = {
			"Workshop Conducted": "Workshop Conducted through SME (Onsite)",
			"Workshop": "Workshop Conducted through SME (Onsite)",
			"Workshop Arranged": "Workshop Arranged",
			"Teachers Training Meeting": "Teachers Training Meeting (Onsite School)",
		}.get(vtype, vtype)
		if detail and detail != vtype and not detail.lower().startswith(vtype.lower()):
			return f"{pretty} · {detail}"
		if detail and detail.lower().startswith(vtype.lower()):
			return detail.replace(vtype, pretty, 1) if detail.startswith(vtype) else detail
		return pretty

	if vtype in ("Meeting", "Meeting with Ulama and Educationist"):
		return "Meeting / Ulama and Educationist"

	if vtype == "Headoffice/ Regional Office/ Out of Station Visit":
		return "Head Office / Regional Office / Out of Station Visit"

	return vtype


def _category_active_inactive(row) -> str:
	"""Same Active / Inactive label used in every drilldown Category column."""
	vtype = cstr(row.get("type") or "").strip()
	if vtype == "M&E":
		category, _why = _me_status_note(row)
		if category == "In-Active":
			return "Inactive"
		if category == "Active":
			return "Active"
		return _visit_active_inactive_label(row, vtype) or category or ""
	return _visit_active_inactive_label(row, vtype) or ""


def _inactive_reason_line(row) -> str:
	"""Always emit Inactive reason when Category would show Inactive (any visit type)."""
	if _category_active_inactive(row) != "Inactive":
		return ""

	reason = _clean(row.get("me_inactive_reasons") or row.get("me_reason_of_above"))
	vtype = cstr(row.get("type") or "").strip()
	if vtype == "M&E":
		label, why = _me_status_note(row)
		if why:
			return f"Inactive reason: {label}. {why}"
		if reason:
			return f"Inactive reason: Inactive. {reason}"
		return "Inactive reason: Inactive. Reason not entered on the Field Visit"

	book = _me_norm(row.get("me_mqh_book_status"))
	activity = _me_norm(row.get("me_activity_status"))
	if book == "inactive" or activity == "inactive":
		why = reason or "Marked In-Active on the Field Visit"
		return f"Inactive reason: Inactive. {why}"
	if reason:
		return f"Inactive reason: Inactive. {reason}"
	# Visits / Marketing / etc.: Inactive because no program indicators.
	return (
		"Inactive reason: Inactive. "
		"No TIF program running (QPS / TPS / CEE not affiliated or no active book status)."
	)


def _visit_remarks(row) -> str:
	"""Books / Workshop / Program / Visit Summary (every card drilldown).

	Wherever Category is Inactive, Inactive reason is shown before Visit Summary.
	"""
	notes = []
	for key in (
		"mt_remarks",
		"ot_remarks",
		"school_remarks_follow_up",
		"school_additional_remarks",
		"travel_remarks",
		"ot_academic_task_other",
		"ot_other_official_task_detail",
	):
		val = _strip_pending_school_opening((row.get(key) or "").strip())
		if val and val not in notes:
			notes.append(val)
	notes_text = "; ".join(notes) if notes else "—"
	parts = [
		f"Books: {_books_heading(row) or '—'}",
		f"Workshop: {_workshop_heading(row) or '—'}",
		f"Program: {_program_heading(row) or '—'}",
	]
	inactive_line = _inactive_reason_line(row)
	if inactive_line:
		parts.append(inactive_line)
	parts.append(f"Visit Summary: {notes_text}")
	return " | ".join(parts)


# Free-text "Visit By" fields sometimes get a meeting/visit date typed in by mistake.
_DATE_LIKE_OFFICER = re.compile(
	r"^(?:"
	r"\d{4}[-/]\d{1,2}[-/]\d{1,2}"  # 2026-09-14
	r"|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}"  # 14/09/2026
	r"|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{2,4}"  # 14 Sep 2026 / 14 September 2026
	r")$"
)


def looks_like_date_value(value) -> bool:
	"""True when a Visit By / officer field holds a date typed by mistake."""
	text = cstr(value or "").strip()
	return bool(text and _DATE_LIKE_OFFICER.match(text))


def _resolve_visit_officer(*candidates) -> str:
	"""First non-empty Visit By that is not a date; used in drilldown Officer column."""
	for raw in candidates:
		text = cstr(raw or "").strip()
		if text and not looks_like_date_value(text):
			return text
	return ""


def _owner_display_names(owners) -> dict:
	"""Map User email → Employee / Field Officer display name."""
	owners = [cstr(o).strip() for o in (owners or []) if cstr(o).strip()]
	if not owners:
		return {}
	out = {}
	for row in frappe.db.sql(
		"""
		SELECT user_id, employee_name
		FROM `tabEmployee`
		WHERE user_id IN %(owners)s AND IFNULL(employee_name, '') != ''
		""",
		{"owners": tuple(owners)},
		as_dict=True,
	):
		out[row.user_id] = row.employee_name
	missing = [o for o in owners if o not in out]
	if missing and frappe.db.exists("DocType", "Field Officer"):
		for row in frappe.db.sql(
			"""
			SELECT user, COALESCE(NULLIF(TRIM(name1), ''), NULLIF(TRIM(name), '')) AS label
			FROM `tabField Officer`
			WHERE user IN %(owners)s
			""",
			{"owners": tuple(missing)},
			as_dict=True,
		):
			if row.label:
				out[row.user] = row.label
	return out


def _normalize_school_sql(expr: str) -> str:
	"""Lowercase school key; strip spaces/tabs so KPI cards and drilldown lists match."""
	# MySQL TRIM() only drops spaces (0x20), not tabs — school names often have trailing tabs.
	cleaned = f"REPLACE(REPLACE(REPLACE({expr}, CHAR(9), ' '), CHAR(10), ' '), CHAR(13), ' ')"
	return f"LOWER(TRIM(REGEXP_REPLACE({cleaned}, ' +', ' ')))"


def _school_sql(alias="fv"):
	"""Display / resolve school name (preserves original casing for UI)."""
	a = alias
	return f"""COALESCE(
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


def _school_key_sql(alias="fv"):
	"""Distinct-school key matching SME KPI `_school_expr`."""
	return _normalize_school_sql(_school_sql(alias))


def _has_named_school_sql(alias="fv"):
	"""Match KPI distinct-school counts: only rows that resolve to a school name."""
	return f"NULLIF(({_school_key_sql(alias)}), '') IS NOT NULL"


def _school_unapproved_sql(alias="fv"):
	a = alias
	return f"""CASE
		WHEN NULLIF(TRIM({a}.school_name), '') IS NOT NULL THEN 0
		WHEN NULLIF(TRIM({a}.pending_school_name), '') IS NOT NULL THEN 1
		WHEN EXISTS (
			SELECT 1
			FROM `tabSchool Opening Application` soa
			WHERE soa.name = {a}.reference
			LIMIT 1
		) THEN 1
		ELSE 0
	END"""


def _row_has_running_program(row) -> bool:
	"""True when any book / workshop / program indicator is set (Active Schools logic)."""
	vtype = _clean(row.get("type"))
	if vtype in (
		"Workshop Conducted",
		"Workshop",
		"Workshop Arranged",
		"Training",
		"Teachers Training Meeting",
	):
		return True
	if cstr(row.get("me_mqh_book_status") or "").strip():
		return True
	teachers = _clean(row.get("me_teachers_training_session"))
	if teachers.lower() in ("1", "yes", "y", "true"):
		return True
	for field, _label in PROGRAM_SERVICE_LABELS:
		if _yes(row.get(field)):
			return True
	if _yes(row.get("mt_mqh_sample_provided")):
		return True
	for key in ("qps_affiliated", "tps_affiliated", "cee_affiliated"):
		aff = _clean(row.get(key))
		if aff.lower().startswith("yes"):
			return True
	return False


def _visit_active_inactive_label(row, vtype: str) -> str:
	"""Active / Inactive suffix for Category on school-related visits."""
	if vtype not in ("Visits", "Marketing", "Registration of New Schools", "M&E"):
		return ""
	book = _me_norm(row.get("me_mqh_book_status"))
	activity = _me_norm(row.get("me_activity_status"))
	if book == "active" or activity == "active":
		return "Active"
	if book == "inactive" or activity == "inactive":
		return "Inactive"
	return "Active" if _row_has_running_program(row) else "Inactive"


def _with_active_inactive_bracket(category: str, row, vtype: str) -> str:
	label = _visit_active_inactive_label(row, vtype)
	if not label:
		return category or ""
	base = (category or "").strip()
	# Avoid doubling if already present
	low = base.lower()
	if low.endswith("(active)") or low.endswith("(inactive)") or low.endswith("(in-active)"):
		return base
	if base:
		return f"{base} ({label})"
	return label


def _me_activity_bucket(status: str | None, book_status: str | None = None) -> str:
	"""M&E status. Active book status is not treated as In-Active when activity is blank."""
	label, _why = _me_status_note(
		{"me_activity_status": status, "me_mqh_book_status": book_status}
	)
	return label


def _monitoring_category_breakdown(rows: list) -> list[dict]:
	buckets: dict[str, int] = {}
	for r in rows:
		label = _me_activity_bucket(r.get("me_activity_status"), r.get("me_mqh_book_status"))
		buckets[label] = buckets.get(label, 0) + 1
	order = {_("Active"): 0, _("In-Active"): 1}
	return sorted(
		[{"type": k, "count": v} for k, v in buckets.items()],
		key=lambda x: (order.get(x["type"], 9), x["type"]),
	)


def _enrolment_participant_rows(visits: list) -> list[dict]:
	"""One row per enrolled participant, tagged with the field officer on the visit."""
	if not visits or not frappe.db.table_exists("Field Visit Enrolment Participant"):
		return []
	by_visit = {v["name"]: v for v in visits if v.get("name")}
	if not by_visit:
		return []
	rows = frappe.db.sql(
		"""
		SELECT
			parent AS visit,
			participant_name,
			contact_number,
			city,
			province,
			enroll_in_course,
			date_of_enrolment,
			other_special_session_name
		FROM `tabField Visit Enrolment Participant`
		WHERE parent IN %(names)s
		ORDER BY IFNULL(date_of_enrolment, '1000-01-01') DESC, idx ASC
		""",
		{"names": tuple(by_visit)},
		as_dict=True,
	)
	out = []
	for row in rows:
		visit = by_visit.get(row.visit) or {}
		course = (row.enroll_in_course or "").strip()
		if course == "Other Special Session Offered by TIF" and (row.other_special_session_name or "").strip():
			course = (row.other_special_session_name or "").strip()
		out.append(
			{
				"name": (row.participant_name or "").strip(),
				"contact": (row.contact_number or "").strip(),
				"city": (row.city or "").strip(),
				"province": (row.province or "").strip(),
				"course": course,
				"date": str(row.date_of_enrolment) if row.date_of_enrolment else (visit.get("visit_date") or ""),
				"officer": visit.get("officer") or "",
				"school": visit.get("school") or "",
				"visit": row.visit,
				"url": visit.get("url") or f"/field-visit-easy?name={row.visit}",
			}
		)
	return out


# Types where school on the parent Field Visit is optional (child rows may have school).
OPTIONAL_SCHOOL_TYPES = frozenset(
	{
		"Enrolment of Volunteers",
		"Enrolment of Ambassadors",
		"Enrolment of Participants",
		"Enrolment of Participant in ELP/ TECC/ TTC/ Online Tajweed",
	}
)


def _volunteer_school_by_visit(names: list[str]) -> dict[str, str]:
	"""First non-empty volunteer/ambassador school per visit (Customer name or label)."""
	if not names:
		return {}
	out: dict[str, str] = {}
	if frappe.db.table_exists("Field Visit Volunteer"):
		rows = frappe.db.sql(
			"""
			SELECT vv.parent AS visit,
				COALESCE(
					NULLIF(TRIM(c.customer_name), ''),
					NULLIF(TRIM(vv.school), '')
				) AS school
			FROM `tabField Visit Volunteer` vv
			LEFT JOIN `tabCustomer` c ON c.name = vv.school
			WHERE vv.parent IN %(names)s
			  AND NULLIF(TRIM(vv.school), '') IS NOT NULL
			ORDER BY vv.idx ASC
			""",
			{"names": tuple(names)},
			as_dict=True,
		)
		for row in rows:
			if row.visit not in out and (row.school or "").strip():
				out[row.visit] = (row.school or "").strip()
	if frappe.db.table_exists("Field Visit Ambassador"):
		rows = frappe.db.sql(
			"""
			SELECT aa.parent AS visit,
				COALESCE(
					NULLIF(TRIM(c.customer_name), ''),
					NULLIF(TRIM(aa.school), '')
				) AS school
			FROM `tabField Visit Ambassador` aa
			LEFT JOIN `tabCustomer` c ON c.name = aa.school
			WHERE aa.parent IN %(names)s
			  AND NULLIF(TRIM(aa.school), '') IS NOT NULL
			ORDER BY aa.idx ASC
			""",
			{"names": tuple(names)},
			as_dict=True,
		)
		for row in rows:
			if row.visit not in out and (row.school or "").strip():
				out[row.visit] = (row.school or "").strip()
	return out


def _volunteer_participant_rows(visits: list) -> list[dict]:
	"""One row per Field Visit Volunteer, tagged with officer / visit."""
	if not visits or not frappe.db.table_exists("Field Visit Volunteer"):
		return []
	by_visit = {v["name"]: v for v in visits if v.get("name")}
	if not by_visit:
		return []
	rows = frappe.db.sql(
		"""
		SELECT
			vv.parent AS visit,
			vv.volunteer_name,
			vv.contact_number,
			vv.email,
			vv.profession,
			vv.contribution,
			vv.city,
			vv.province,
			vv.area,
			vv.address,
			vv.volunteer_form_submitted,
			vv.remarks,
			COALESCE(NULLIF(TRIM(c.customer_name), ''), NULLIF(TRIM(vv.school), '')) AS school
		FROM `tabField Visit Volunteer` vv
		LEFT JOIN `tabCustomer` c ON c.name = vv.school
		WHERE vv.parent IN %(names)s
		ORDER BY vv.idx ASC
		""",
		{"names": tuple(by_visit)},
		as_dict=True,
	)
	out = []
	for row in rows:
		visit = by_visit.get(row.visit) or {}
		out.append(
			{
				"name": (row.volunteer_name or "").strip(),
				"contact": (row.contact_number or "").strip(),
				"email": (row.email or "").strip(),
				"profession": (row.profession or "").strip(),
				"contribution": (row.contribution or "").strip(),
				"city": (row.city or "").strip() or (visit.get("city") or ""),
				"province": (row.province or "").strip() or (visit.get("province") or ""),
				"area": (row.area or "").strip() or (visit.get("area") or ""),
				"address": (row.address or "").strip(),
				"form_submitted": (row.volunteer_form_submitted or "").strip(),
				"remarks": (row.remarks or "").strip(),
				"school": (row.school or "").strip() or (visit.get("school") or ""),
				"date": visit.get("visit_date") or "",
				"officer": visit.get("officer") or "",
				"visit": row.visit,
				"url": visit.get("url") or f"/field-visit-easy?name={row.visit}",
			}
		)
	return out


def _attendance_file_path(file_url: str) -> str | None:
	url = (file_url or "").split("?")[0].strip()
	if url.startswith("/private/files/"):
		name = url.split("/private/files/", 1)[1]
		return frappe.get_site_path("private", "files", name)
	if url.startswith("/files/"):
		name = url.split("/files/", 1)[1]
		return frappe.get_site_path("public", "files", name)
	return None


def _cell_text(value) -> str:
	if value is None:
		return ""
	if isinstance(value, float) and value.is_integer():
		return str(int(value))
	text = str(value).strip()
	if text.endswith(".0") and text[:-2].isdigit():
		return text[:-2]
	return text


def _xlsx_rows(path: str) -> list[dict]:
	"""Read the first sheet. Keys are column letters."""
	import os
	import zipfile
	import xml.etree.ElementTree as ET

	if not path or not os.path.isfile(path):
		return []
	ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
	try:
		with zipfile.ZipFile(path) as book:
			shared = []
			if "xl/sharedStrings.xml" in book.namelist():
				root = ET.fromstring(book.read("xl/sharedStrings.xml"))
				for si in root.findall("m:si", ns):
					shared.append("".join(t.text or "" for t in si.findall(".//m:t", ns)))
			sheet_name = "xl/worksheets/sheet1.xml"
			if sheet_name not in book.namelist():
				sheets = [n for n in book.namelist() if n.startswith("xl/worksheets/sheet")]
				if not sheets:
					return []
				sheet_name = sorted(sheets)[0]
			root = ET.fromstring(book.read(sheet_name))
	except Exception:
		return []

	rows: dict[int, dict] = {}
	for cell in root.findall(".//m:c", ns):
		ref = cell.get("r") or ""
		col = "".join(ch for ch in ref if ch.isalpha())
		row_no = "".join(ch for ch in ref if ch.isdigit())
		if not col or not row_no:
			continue
		node = cell.find("m:v", ns)
		raw = node.text if node is not None else ""
		if cell.get("t") == "s" and str(raw).isdigit():
			idx = int(raw)
			raw = shared[idx] if idx < len(shared) else ""
		rows.setdefault(int(row_no), {})[col] = _cell_text(raw)
	return [rows[i] for i in sorted(rows)]


def _attendance_sheet_people(file_url: str, visit: dict) -> list[dict]:
	"""Names from the Field Visit attendance Excel (Name, School, Designation, Contact)."""
	path = _attendance_file_path(file_url)
	grid = _xlsx_rows(path) if path else []
	if not grid:
		return []
	header_idx = None
	columns = {}
	for i, row in enumerate(grid[:25]):
		labels = {col: (text or "").strip().lower() for col, text in row.items()}
		found = {}
		for col, label in labels.items():
			if "participant" in label or label in ("name", "attendee name", "teacher name"):
				found.setdefault("name", col)
			elif "school" in label or "organization" in label:
				found.setdefault("school", col)
			elif "designation" in label:
				found.setdefault("designation", col)
			elif "contact" in label or "mobile" in label or "phone" in label:
				found.setdefault("contact", col)
		if "name" in found and len(found) >= 2:
			header_idx = i
			columns = found
			break
	if header_idx is None:
		return []
	people = []
	for row in grid[header_idx + 1 :]:
		name = (row.get(columns.get("name", "")) or "").strip()
		if not name or name.lower() in ("name", "name of participants", "s. #", "s#"):
			continue
		if name.replace(".", "").isdigit():
			continue
		people.append(
			{
				"name": name,
				"contact": (row.get(columns.get("contact", "")) or "").strip(),
				"school": (row.get(columns.get("school", "")) or "").strip() or (visit.get("school") or ""),
				"designation": (row.get(columns.get("designation", "")) or "").strip(),
				"date": visit.get("visit_date") or "",
				"officer": visit.get("officer") or "",
				"visit": visit.get("name") or "",
				"url": visit.get("url") or "",
			}
		)
	return people


def _workshop_participant_rows(visits: list, sheet_by_visit: dict) -> list[dict]:
	"""Named workshop participants from the attendee tables, then the attendance Excel."""
	if not visits:
		return []
	by_visit = {v["name"]: v for v in visits if v.get("name")}
	if not by_visit:
		return []
	names = tuple(by_visit)
	out = []
	covered = set()

	def _add(rows, name_key, contact_key, school_key, date_key, designation_key=""):
		for row in rows:
			visit = by_visit.get(row.parent) or {}
			person = (row.get(name_key) or "").strip()
			if not person:
				continue
			covered.add(row.parent)
			out.append(
				{
					"name": person,
					"contact": (row.get(contact_key) or "").strip(),
					"school": (row.get(school_key) or "").strip() or (visit.get("school") or ""),
					"designation": (row.get(designation_key) or "").strip() if designation_key else "",
					"date": str(row.get(date_key)) if row.get(date_key) else (visit.get("visit_date") or ""),
					"officer": visit.get("officer") or "",
					"visit": row.parent,
					"url": visit.get("url") or f"/field-visit-easy?name={row.parent}",
				}
			)

	if frappe.db.table_exists("Training Attendee"):
		rows = frappe.db.sql(
			"""
			SELECT parent, attendee_name, contact_number, school_organization,
				training_date, designation
			FROM `tabTraining Attendee`
			WHERE parent IN %(names)s
			ORDER BY idx ASC
			""",
			{"names": names},
			as_dict=True,
		)
		_add(rows, "attendee_name", "contact_number", "school_organization", "training_date", "designation")
	if frappe.db.table_exists("Field Visit Workshop Attendee"):
		rows = frappe.db.sql(
			"""
			SELECT parent, attendee_name, contact_number, school_organization, training_date
			FROM `tabField Visit Workshop Attendee`
			WHERE parent IN %(names)s
			ORDER BY idx ASC
			""",
			{"names": names},
			as_dict=True,
		)
		_add(rows, "attendee_name", "contact_number", "school_organization", "training_date")

	for visit_name, visit in by_visit.items():
		if visit_name in covered:
			continue
		sheet = sheet_by_visit.get(visit_name) or ""
		if not sheet:
			continue
		parsed = _attendance_sheet_people(sheet, visit)
		if parsed:
			covered.add(visit_name)
			out.extend(parsed)
	return out


_CAMERA_NAME = re.compile(
	r"(?P<date>20\d{6})[_-](?P<time>\d{6})(?P<ampm>AM|PM)?",
	re.IGNORECASE,
)
_SCREENSHOT_NAME = re.compile(
	r"(?P<year>20\d{2})-(?P<month>\d{2})-(?P<day>\d{2})[^\d]{1,16}"
	r"(?P<hour>\d{1,2})[.\-:](?P<minute>\d{2})[.\-:](?P<second>\d{2})(?:\s*(?P<ampm>AM|PM))?",
	re.IGNORECASE,
)


def _capture_time_from_filename(file_name: str) -> str:
	"""Camera names and laptop screenshots keep the click time in the file name."""
	name = file_name or ""
	match = _CAMERA_NAME.search(name)
	if match:
		raw_date = match.group("date")
		raw_time = match.group("time")
		ampm = (match.group("ampm") or "").upper()
		try:
			year, month, day = int(raw_date[:4]), int(raw_date[4:6]), int(raw_date[6:8])
			hour, minute, second = int(raw_time[:2]), int(raw_time[2:4]), int(raw_time[4:6])
		except ValueError:
			year = month = day = hour = minute = second = 0
			ampm = ""
	else:
		shot = _SCREENSHOT_NAME.search(name)
		if not shot:
			return ""
		try:
			year = int(shot.group("year"))
			month = int(shot.group("month"))
			day = int(shot.group("day"))
			hour = int(shot.group("hour"))
			minute = int(shot.group("minute"))
			second = int(shot.group("second"))
		except (TypeError, ValueError):
			return ""
		ampm = (shot.group("ampm") or "").upper()
	if ampm == "PM" and hour < 12:
		hour += 12
	elif ampm == "AM" and hour == 12:
		hour = 0
	if not (1 <= month <= 12 and 1 <= day <= 31 and 0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= second <= 59):
		return ""
	return f"{year:04d}-{month:02d}-{day:02d} {hour:02d}:{minute:02d}:{second:02d}"


# Attach fields used on Field Visit form for school / visit photos.
_VISIT_IMAGE_FIELDS = (
	("school_picture", "School Picture"),
	("meeting_picture", "Meeting Picture"),
	("training_awareness_pictures", "Training & Awareness"),
	("mt_meeting_picture", "Meeting Picture"),
)


def _visit_images(visit_names: list[str]) -> dict:
	"""Photos on each Field Visit, with the phone capture time when the file name has it.

	Includes File attachments and school/meeting picture fields from the form.
	"""
	if not visit_names:
		return {}
	names = tuple(visit_names)
	rows = frappe.db.sql(
		"""
		SELECT attached_to_name AS visit, file_url, file_name, creation
		FROM `tabFile`
		WHERE attached_to_doctype = 'Field Visit'
		  AND attached_to_name IN %(names)s
		  AND (
			LOWER(file_name) LIKE '%%.jpg'
			OR LOWER(file_name) LIKE '%%.jpeg'
			OR LOWER(file_name) LIKE '%%.png'
			OR LOWER(file_name) LIKE '%%.webp'
		  )
		ORDER BY creation ASC
		""",
		{"names": names},
		as_dict=True,
	)
	out: dict[str, list] = {}
	seen = set()
	for row in rows:
		url = (row.file_url or "").strip()
		if not url:
			continue
		key = (row.visit, url)
		if key in seen:
			continue
		seen.add(key)
		captured = _capture_time_from_filename(row.file_name or "")
		out.setdefault(row.visit, []).append(
			{
				"url": url,
				"file_name": row.file_name or "",
				"label": "Attachment",
				"captured": captured,
				"uploaded": str(row.creation)[:19] if row.creation else "",
			}
		)

	# Also pull form Attach fields (school_picture etc.) in case File rows are missing.
	field_sql = ", ".join(f"fv.`{fname}`" for fname, _ in _VISIT_IMAGE_FIELDS)
	field_rows = frappe.db.sql(
		f"""
		SELECT fv.name AS visit, {field_sql}
		FROM `tabField Visit` fv
		WHERE fv.name IN %(names)s
		""",
		{"names": names},
		as_dict=True,
	)
	file_meta = {}
	pending_urls = []
	for row in field_rows:
		for fname, label in _VISIT_IMAGE_FIELDS:
			url = cstr(row.get(fname) or "").strip()
			if not url:
				continue
			key = (row.visit, url)
			if key in seen:
				continue
			seen.add(key)
			pending_urls.append(url)
			out.setdefault(row.visit, []).append(
				{
					"url": url,
					"file_name": url.rsplit("/", 1)[-1],
					"label": label,
					"captured": _capture_time_from_filename(url),
					"uploaded": "",
				}
			)

	if pending_urls:
		meta_rows = frappe.db.sql(
			"""
			SELECT file_url, file_name, MIN(creation) AS creation
			FROM `tabFile`
			WHERE file_url IN %(urls)s
			GROUP BY file_url, file_name
			""",
			{"urls": tuple(sorted(set(pending_urls)))},
			as_dict=True,
		)
		for m in meta_rows:
			url = (m.file_url or "").strip()
			if not url:
				continue
			file_meta[url] = {
				"file_name": m.file_name or "",
				"uploaded": str(m.creation)[:19] if m.creation else "",
				"captured": _capture_time_from_filename(m.file_name or url),
			}
		for visit, images in out.items():
			for img in images:
				meta = file_meta.get(img.get("url") or "")
				if not meta:
					continue
				if meta.get("uploaded") and not img.get("uploaded"):
					img["uploaded"] = meta["uploaded"]
				if meta.get("captured") and not img.get("captured"):
					img["captured"] = meta["captured"]
				if meta.get("file_name"):
					img["file_name"] = meta["file_name"]

	return out


@frappe.whitelist()
def get_visit_drilldown(filters=None, metric=None, staff=None):
	"""Return Field Visit rows that make up a report number."""
	if not frappe.has_permission("Field Visit", "read"):
		frappe.throw(_("You are not permitted to view Field Visit data."), frappe.PermissionError)

	filters = _parse(filters)
	metric = (metric or filters.get("metric") or "visits").strip().lower()
	staff = (staff or filters.get("staff") or filters.get("user") or "").strip()
	from_date = getdate(filters.get("from_date"))
	to_date = getdate(filters.get("to_date"))
	if not from_date or not to_date:
		frappe.throw(_("From Date and To Date are required."))
	if from_date > to_date:
		frappe.throw(_("From Date cannot be after To Date."))

	visit_day = visit_day_sql("fv")
	submitted_only = cint(filters.get("submitted_only") or filters.get("submitted") or 0)
	sme_kpi = cint(filters.get("sme_kpi") or 0)
	if sme_kpi:
		from tif_customization.tif_customization.sme_kpi_policy import submitted_only as kpi_submitted_only

		submitted_only = 1 if kpi_submitted_only() else 0
		if metric == "new_school_registration":
			metric = "new_schools"
	province = (filters.get("province") or "").strip()
	city = (filters.get("city") or "").strip()
	docstatus_sql = "fv.docstatus = 1" if submitted_only else "fv.docstatus < 2"
	metric_condition = _metric_condition(metric, "fv")
	if sme_kpi and metric in ("model_school_a", "model_school_b", "model_school_c"):
		# Classify below using the maximum department count across each school's visits.
		metric_condition = f"({registered_school_sql('fv')}) AND ({_has_named_school_sql('fv')})"
	conditions = [
		docstatus_sql,
		f"{visit_day} BETWEEN %(from_date)s AND %(to_date)s",
		metric_condition,
	]
	params = {"from_date": from_date, "to_date": to_date}
	apply_team_scope_to_conditions(conditions, params, alias="fv")
	supervisor = (filters.get("supervisor") or "").strip()
	sme_roster = cint(filters.get("sme_roster") or 0)
	from tif_customization.tif_customization.sme_kpi_attribution import kpi_staff_match_sql

	def match_staff(values):
		if sme_kpi:
			return kpi_staff_match_sql(values, "fv", "staff_tokens")
		return staff_match_sql("fv", "staff_tokens")

	if staff:
		tokens = _kpi_staff_tokens(staff) if sme_kpi else expand_staff_tokens(staff)
		params["staff_tokens"] = tuple(t.lower() for t in tokens) or ("__none__",)
		conditions.append(match_staff(tokens))
	elif supervisor:
		# KPI / total clicks with a supervisor filter: only that supervisor's assigned FOs.
		team_tokens = _supervisor_team_tokens(supervisor)
		params["staff_tokens"] = tuple(t.lower() for t in team_tokens) or ("__none__",)
		conditions.append(match_staff(team_tokens))
	elif sme_roster:
		# Match SME Summary outcome cards: only the report's SME / FO roster.
		from tif_customization.tif_customization.page.sme_summary_report_copy.sme_summary_report_copy import (
			_get_sme_staff,
			_staff_token_list,
		)

		roster_tokens = _staff_token_list(_get_sme_staff(filters))
		params["staff_tokens"] = tuple(t.lower() for t in roster_tokens) or ("__none__",)
		conditions.append(match_staff(roster_tokens))
	if province:
		conditions.append(
			"""COALESCE(
				NULLIF(TRIM(fv.province), ''),
				NULLIF(TRIM(fv.me_province), ''),
				NULLIF(TRIM(fv.training_province), '')
			) = %(province)s"""
		)
		params["province"] = province
	if city:
		conditions.append(
			"""COALESCE(
				NULLIF(TRIM(fv.city), ''),
				NULLIF(TRIM(fv.me_city), ''),
				NULLIF(TRIM(fv.training_city), ''),
				NULLIF(TRIM(fv.mt_city), '')
			) = %(city)s"""
		)
		params["city"] = city

	where_sql = " AND ".join(f"({c})" for c in conditions)
	if sme_kpi and metric in ("model_school_a", "model_school_b", "model_school_c"):
		school_key = _school_key_sql("fv")
		model_rows = frappe.db.sql(
			f"""
			SELECT fv.name, {school_key} AS school_key, {department_count_sql('fv')} AS model_dept
			FROM `tabField Visit` fv
			WHERE {where_sql}
			""",
			params,
			as_dict=True,
		)
		max_dept = {}
		for row in model_rows:
			key = row.school_key
			max_dept[key] = max(max_dept.get(key, 0), cint(row.model_dept))

		def matches_model(dept):
			if metric == "model_school_a":
				return dept >= 3
			if metric == "model_school_b":
				return dept == 2
			return dept <= 1

		model_names = [row.name for row in model_rows if matches_model(max_dept[row.school_key])]
		params["kpi_model_names"] = tuple(model_names) or ("__none__",)
		where_sql += " AND fv.name IN %(kpi_model_names)s"
	rows = frappe.db.sql(
		f"""
		SELECT
			fv.name,
			fv.type,
			fv.creation AS doc_created,
			fv.docstatus,
			fv.owner,
			fv.visit_by,
			fv.me_visit_by,
			fv.mt_visit_by,
			fv.training_entry_filled_by,
			fv.marketing_visit_category,
			fv.me_activity_status,
			fv.me_inactive_reasons,
			fv.me_reason_of_above,
			fv.mt_remarks,
			fv.ot_remarks,
			fv.school_remarks_follow_up,
			fv.school_additional_remarks,
			fv.travel_remarks,
			fv.ot_academic_task_other,
			fv.ot_other_official_task_detail,
			fv.attendance_sheet_excel,
			{VISIT_REMARKS_EXTRA_SELECT},
			{visit_day} AS visit_date,
			{_school_sql("fv")} AS school,
			{_school_unapproved_sql("fv")} AS school_unapproved,
			COALESCE(NULLIF(TRIM(fv.province), ''), NULLIF(TRIM(fv.me_province), '')) AS province,
			COALESCE(NULLIF(TRIM(fv.area), ''), NULLIF(TRIM(fv.me_area), '')) AS area,
			COALESCE(NULLIF(TRIM(fv.city), ''), NULLIF(TRIM(fv.me_city), '')) AS city
		FROM `tabField Visit` fv
		WHERE {where_sql}
		ORDER BY visit_date DESC, fv.creation DESC
		LIMIT 1000
		""",
		params,
		as_dict=True,
	)

	status_map = {0: "Draft", 1: "Submitted", 2: "Cancelled"}
	out = []
	by_type = {}
	owner_names = _owner_display_names([r.owner for r in rows if r.owner])
	child_schools = _volunteer_school_by_visit([r.name for r in rows])
	for r in rows:
		vtype = r.type or "Other"
		by_type[vtype] = by_type.get(vtype, 0) + 1
		officer = _resolve_visit_officer(
			r.visit_by,
			r.me_visit_by,
			r.mt_visit_by,
			r.training_entry_filled_by,
			owner_names.get(r.owner) or r.owner,
		)
		# Category + Inactive reason share the same Active/Inactive helper.
		category = _category_active_inactive(r)
		remarks = _visit_remarks(r)
		school = (r.school or "").strip() or child_schools.get(r.name, "")
		# Volunteer / ambassador / participant enrolment: school is optional on the visit.
		school_optional = vtype in OPTIONAL_SCHOOL_TYPES or metric == "volunteers"
		out.append(
			{
				"name": r.name,
				"type": vtype,
				"type_label": _type_task_label(r),
				"visit_date": str(r.visit_date) if r.visit_date else "",
				"doc_created": str(r.doc_created)[:19] if r.doc_created else "",
				"school": school,
				"school_unapproved": cint(r.school_unapproved),
				"school_missing": 0 if school or school_optional else 1,
				"province": r.province or "",
				"area": r.area or "",
				"city": r.city or "",
				"officer": officer,
				"status": status_map.get(r.docstatus, r.docstatus),
				"category": category,
				"remarks": remarks,
				"participants": cint(r.training_no_of_participants),
				"url": f"/field-visit-easy?name={r.name}",
				"images": [],
			}
		)

	images_by_visit = _visit_images([v["name"] for v in out])
	for visit in out:
		visit["images"] = images_by_visit.get(visit["name"]) or []

	sheet_by_visit = {r.name: r.attendance_sheet_excel or "" for r in rows}
	if metric == "enrolment":
		participants = _enrolment_participant_rows(out)
	elif metric == "volunteers":
		participants = _volunteer_participant_rows(out)
	elif metric == "workshop_registration":
		participants = _workshop_participant_rows(out, sheet_by_visit)
	else:
		participants = []

	if metric in ("monitoring", "me"):
		breakdown = _monitoring_category_breakdown(rows)
	elif metric in ("enrolment", "volunteers"):
		breakdown = []
	else:
		breakdown = [{"type": k, "count": v} for k, v in sorted(by_type.items(), key=lambda x: (-x[1], x[0]))]
	label = METRIC_LABELS.get(metric, metric.replace("_", " ").title())
	parts = [f"{b['type']} {b['count']}" for b in breakdown]
	subtitle = " · ".join(parts) if parts else _("No documents")
	school_metrics = {
		"model_school_a",
		"model_school_b",
		"model_school_c",
		"model_school_0",
		"model_0",
		"inactive_schools",
		"new_schools",
		"new_school",
		"active_schools",
		"total_schools",
	}
	# Merge imported Online Workshop Participant rows into this card's drilldown.
	if metric == "online_participants":
		try:
			from tif_customization.tif_customization.api.online_workshop_import import (
				imported_online_rows,
			)

			raw_tokens = params.get("staff_tokens") if isinstance(params, dict) else None
			if raw_tokens is None:
				imported = imported_online_rows(from_date, to_date, [])
			elif list(raw_tokens) == ["__none__"]:
				imported = []
			else:
				token_list = [t for t in raw_tokens if t and t != "__none__"]
				imported = imported_online_rows(from_date, to_date, token_list)
			out.extend(imported)
		except Exception:
			frappe.log_error(frappe.get_traceback(), "online_workshop_import_drilldown")

	if metric == "enrolment":
		count = len(participants)
	elif metric == "volunteers":
		count = len(participants) or len(out)
	elif metric == "workshop_registration":
		count = sum(cint(v.get("participants")) for v in out)
	elif metric == "online_participants":
		# Card counts heads (participants), not workshop documents.
		count = sum(cint(v.get("participants")) for v in out)
	elif metric in school_metrics:
		# Distinct schools (normalized), not visit rows — matches KPI cards.
		count = len(
			{
				" ".join(cstr(v.get("school") or "").split()).strip().lower()
				for v in out
				if cstr(v.get("school") or "").strip()
			}
		)
	else:
		count = len(out)

	return {
		"metric": metric,
		"label": label,
		"count": count,
		"breakdown": breakdown,
		"subtitle": subtitle,
		"title": _("{0}: {1}").format(label, count),
		"from_date": str(from_date),
		"to_date": str(to_date),
		"staff": staff,
		"rows": out,
		"participants": participants,
	}


@frappe.whitelist()
def get_total_schools_by_province(filters=None):
	"""Province school counts with disjoint buckets (no double-counting).

	- Active Schools: active program, NOT newly registered in the period
	- Active New Schools: newly registered in the period only
	- Model 0: no program, and not counted as new
	- Total = Active + Active New + Model 0
	"""
	if not frappe.has_permission("Field Visit", "read"):
		frappe.throw(_("You are not permitted to view Field Visit data."), frappe.PermissionError)

	filters = _parse(filters)
	from_date = getdate(filters.get("from_date"))
	to_date = getdate(filters.get("to_date"))
	if not from_date or not to_date:
		frappe.throw(_("From Date and To Date are required."))
	if from_date > to_date:
		frappe.throw(_("From Date cannot be after To Date."))

	visit_day = visit_day_sql("fv")
	submitted_only = cint(filters.get("submitted_only") or filters.get("submitted") or 0)
	docstatus_sql = "fv.docstatus = 1" if submitted_only else "fv.docstatus < 2"
	school_expr = _school_sql("fv")
	province_expr = """COALESCE(
		NULLIF(TRIM(fv.province), ''),
		NULLIF(TRIM(fv.me_province), ''),
		NULLIF(TRIM(fv.training_province), ''),
		'—'
	)"""
	active_sql = registered_school_sql("fv")
	model0_sql = (
		f"NOT ({registered_school_sql('fv')}) AND ({school_field_visit_type_sql('fv')})"
	)
	new_sql = _metric_condition("new_schools", "fv")
	named = _has_named_school_sql("fv")
	total_cond = f"""({named}) AND (
		({active_sql}) OR ({model0_sql}) OR ({new_sql})
	)"""

	conditions = [
		docstatus_sql,
		f"{visit_day} BETWEEN %(from_date)s AND %(to_date)s",
		total_cond,
	]
	params = {"from_date": from_date, "to_date": to_date}
	apply_team_scope_to_conditions(conditions, params, alias="fv")

	staff = (filters.get("staff") or filters.get("user") or "").strip()
	supervisor = (filters.get("supervisor") or "").strip()
	if staff:
		tokens = expand_staff_tokens(staff)
		params["staff_tokens"] = tuple(t.lower() for t in tokens) or ("__none__",)
		conditions.append(staff_match_sql("fv", "staff_tokens"))
	elif supervisor:
		team_tokens = _supervisor_team_tokens(supervisor)
		params["staff_tokens"] = tuple(t.lower() for t in team_tokens) or ("__none__",)
		conditions.append(staff_match_sql("fv", "staff_tokens"))
	elif cint(filters.get("sme_roster") or 0):
		# Same SME / FO roster as the Model A/B/C split, so A + B + C = Active + Active New
		from tif_customization.tif_customization.page.sme_summary_report_copy.sme_summary_report_copy import (
			_get_sme_staff,
			_staff_token_list,
		)

		roster_tokens = _staff_token_list(_get_sme_staff(filters))
		params["staff_tokens"] = tuple(t.lower() for t in roster_tokens) or ("__none__",)
		conditions.append(staff_match_sql("fv", "staff_tokens"))

	# Tab/newline-safe key (same as Model A/B/C) so "School\t" and "School" count once
	school_key = _school_key_sql("fv")
	where_sql = " AND ".join(conditions)
	# Mutually exclusive: new-in-period wins over Active / Model 0.
	rows = frappe.db.sql(
		f"""
		SELECT
			province,
			SUM(CASE WHEN is_new = 0 AND is_active = 1 THEN 1 ELSE 0 END) AS active,
			SUM(CASE WHEN is_new = 1 THEN 1 ELSE 0 END) AS active_new,
			SUM(CASE WHEN is_new = 0 AND is_active = 0 AND is_model0 = 1 THEN 1 ELSE 0 END) AS model_0,
			COUNT(*) AS total
		FROM (
			SELECT
				{school_key} AS school_key,
				MAX({province_expr}) AS province,
				MAX(CASE WHEN ({active_sql}) THEN 1 ELSE 0 END) AS is_active,
				MAX(CASE WHEN ({new_sql}) THEN 1 ELSE 0 END) AS is_new,
				MAX(CASE WHEN ({model0_sql}) THEN 1 ELSE 0 END) AS is_model0
			FROM `tabField Visit` fv
			WHERE {where_sql}
			GROUP BY {school_key}
		) school_rows
		GROUP BY province
		ORDER BY total DESC, province ASC
		""",
		params,
		as_dict=True,
	)

	out = []
	sum_active = sum_active_new = sum_model0 = sum_total = 0
	for r in rows:
		active = cint(r.active)
		active_new = cint(r.active_new)
		model0 = cint(r.model_0)
		total = active + active_new + model0
		sum_active += active
		sum_active_new += active_new
		sum_model0 += model0
		sum_total += total
		out.append(
			{
				"province": cstr(r.province or "—").strip() or "—",
				"active": active,
				"active_new": active_new,
				"new_schools": active_new,
				"model_0": model0,
				"total": total,
			}
		)

	return {
		"from_date": str(from_date),
		"to_date": str(to_date),
		"rows": out,
		"totals": {
			"active": sum_active,
			"active_new": sum_active_new,
			"new_schools": sum_active_new,
			"model_0": sum_model0,
			"total": sum_total,
		},
		"title": _("Total Schools by Province"),
	}


@frappe.whitelist()
def get_schools_monthly_breakup(filters=None):
	"""Month-wise distinct school counts (Number of School + Total Schools buckets)."""
	if not frappe.has_permission("Field Visit", "read"):
		frappe.throw(_("You are not permitted to view Field Visit data."), frappe.PermissionError)

	from calendar import month_abbr
	from dateutil.relativedelta import relativedelta

	filters = _parse(filters)
	from_date = getdate(filters.get("from_date"))
	to_date = getdate(filters.get("to_date"))
	if not from_date or not to_date:
		frappe.throw(_("From Date and To Date are required."))
	if from_date > to_date:
		frappe.throw(_("From Date cannot be after To Date."))

	visit_day = visit_day_sql("fv")
	submitted_only = cint(filters.get("submitted_only") or filters.get("submitted") or 0)
	docstatus_sql = "fv.docstatus = 1" if submitted_only else "fv.docstatus < 2"
	school_expr = _school_sql("fv")
	active_sql = registered_school_sql("fv")
	model0_sql = (
		f"NOT ({registered_school_sql('fv')}) AND ({school_field_visit_type_sql('fv')})"
	)
	new_sql = _metric_condition("new_schools", "fv")
	named = _has_named_school_sql("fv")

	conditions = [
		docstatus_sql,
		f"{visit_day} BETWEEN %(from_date)s AND %(to_date)s",
		named,
	]
	params = {"from_date": from_date, "to_date": to_date}
	apply_team_scope_to_conditions(conditions, params, alias="fv")

	staff = (filters.get("staff") or filters.get("user") or "").strip()
	supervisor = (filters.get("supervisor") or "").strip()
	if staff:
		tokens = expand_staff_tokens(staff)
		params["staff_tokens"] = tuple(t.lower() for t in tokens) or ("__none__",)
		conditions.append(staff_match_sql("fv", "staff_tokens"))
	elif supervisor:
		team_tokens = _supervisor_team_tokens(supervisor)
		params["staff_tokens"] = tuple(t.lower() for t in team_tokens) or ("__none__",)
		conditions.append(staff_match_sql("fv", "staff_tokens"))

	province = cstr(filters.get("province") or "").strip()
	city = cstr(filters.get("city") or "").strip()
	if province:
		conditions.append(
			"""COALESCE(
				NULLIF(TRIM(fv.province), ''),
				NULLIF(TRIM(fv.me_province), ''),
				NULLIF(TRIM(fv.training_province), '')
			) = %(province)s"""
		)
		params["province"] = province
	if city:
		conditions.append(
			"""COALESCE(
				NULLIF(TRIM(fv.city), ''),
				NULLIF(TRIM(fv.me_city), ''),
				NULLIF(TRIM(fv.training_city), ''),
				NULLIF(TRIM(fv.mt_city), '')
			) = %(city)s"""
		)
		params["city"] = city

	where_sql = " AND ".join(f"({c})" for c in conditions)
	rows = frappe.db.sql(
		f"""
		SELECT
			DATE_FORMAT({visit_day}, '%%Y-%%m') AS month_key,
			LOWER(TRIM({school_expr})) AS school_key,
			MAX(CASE WHEN fv.type IN ('Marketing', 'Visits', 'Registration of New Schools') THEN 1 ELSE 0 END) AS is_marketing,
			MAX(CASE WHEN fv.type = 'M&E' THEN 1 ELSE 0 END) AS is_me,
			MAX(CASE WHEN ({active_sql}) THEN 1 ELSE 0 END) AS is_active,
			MAX(CASE WHEN ({new_sql}) THEN 1 ELSE 0 END) AS is_new,
			MAX(CASE WHEN ({model0_sql}) THEN 1 ELSE 0 END) AS is_model0
		FROM `tabField Visit` fv
		WHERE {where_sql}
		  AND IFNULL(TRIM({school_expr}), '') != ''
		GROUP BY DATE_FORMAT({visit_day}, '%%Y-%%m'), LOWER(TRIM({school_expr}))
		""",
		params,
		as_dict=True,
	)

	by_month = {}
	for r in rows:
		key = cstr(r.month_key or "").strip()
		if not key:
			continue
		bucket = by_month.setdefault(
			key,
			{"number_of_school": 0, "active": 0, "active_new": 0, "model_0": 0, "total": 0},
		)
		# Number of School = unique schools in marketing visits + unique schools in M&E visits
		# (same rule as the SME and Supervisor Report card).
		bucket["number_of_school"] += cint(r.is_marketing) + cint(r.is_me)
		is_new = cint(r.is_new)
		is_active = cint(r.is_active)
		is_model0 = cint(r.is_model0)
		if is_new:
			bucket["active_new"] += 1
			bucket["total"] += 1
		elif is_active:
			bucket["active"] += 1
			bucket["total"] += 1
		elif is_model0:
			bucket["model_0"] += 1
			bucket["total"] += 1

	# Fill every month in range so blank months still show.
	cursor = from_date.replace(day=1)
	end = to_date.replace(day=1)
	out = []
	sum_number = sum_active = sum_active_new = sum_model0 = sum_total = 0
	while cursor <= end:
		key = cursor.strftime("%Y-%m")
		b = by_month.get(key) or {
			"number_of_school": 0,
			"active": 0,
			"active_new": 0,
			"model_0": 0,
			"total": 0,
		}
		label = f"{month_abbr[cursor.month]} {cursor.year}"
		out.append(
			{
				"month": key,
				"month_label": label,
				"number_of_school": cint(b["number_of_school"]),
				"active": cint(b["active"]),
				"active_new": cint(b["active_new"]),
				"model_0": cint(b["model_0"]),
				"total": cint(b["total"]),
			}
		)
		sum_number += cint(b["number_of_school"])
		sum_active += cint(b["active"])
		sum_active_new += cint(b["active_new"])
		sum_model0 += cint(b["model_0"])
		sum_total += cint(b["total"])
		cursor = cursor + relativedelta(months=1)

	return {
		"from_date": str(from_date),
		"to_date": str(to_date),
		"rows": out,
		"totals": {
			"number_of_school": sum_number,
			"active": sum_active,
			"active_new": sum_active_new,
			"model_0": sum_model0,
			"total": sum_total,
		},
		"title": _("Number of School — Monthly Breakup"),
	}
