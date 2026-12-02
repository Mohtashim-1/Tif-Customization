# Copyright (c) 2026, TIF Customization and contributors
# License: MIT
"""Field lead → field staff scoping for Field Visit visibility."""

from __future__ import annotations

import re
from contextlib import contextmanager

import frappe
from frappe.utils import cint


# ---------------------------------------------------------------------------
# Optional location scope (Province / City) for report KPI queries.
# While active, visits outside the province / city get a NULL visit date, so every
# "visit date BETWEEN from AND to" condition drops them. Off by default.
# ---------------------------------------------------------------------------


def _scope_literal(value) -> str:
	# Values are inlined (helpers return SQL fragments). Drop % so pyformat queries stay valid.
	return frappe.db.escape(str(value).replace("%", "").strip())


def location_scope_sql(alias: str | None = "fv") -> str:
	"""Condition for the active location scope, or "" when no scope is set."""
	scope = getattr(frappe.local, "fv_location_scope", None) or {}
	p = f"{alias}." if alias else ""
	parts = []
	if scope.get("province"):
		parts.append(
			f"""COALESCE(NULLIF(TRIM({p}province), ''), NULLIF(TRIM({p}me_province), ''),
			NULLIF(TRIM({p}training_province), '')) = {_scope_literal(scope["province"])}"""
		)
	if scope.get("city"):
		parts.append(
			f"""COALESCE(NULLIF(TRIM({p}city), ''), NULLIF(TRIM({p}me_city), ''),
			NULLIF(TRIM({p}training_city), ''), NULLIF(TRIM({p}mt_city), '')) = {_scope_literal(scope["city"])}"""
		)
	return " AND ".join(f"({x})" for x in parts)


def scope_date_expr(expr: str, alias: str | None = "fv") -> str:
	"""Wrap a visit-date expression so it is NULL outside the active location scope."""
	cond = location_scope_sql(alias)
	return f"(CASE WHEN {cond} THEN {expr} END)" if cond else expr


@contextmanager
def visit_location_scope(province: str | None = None, city: str | None = None):
	"""Limit visit_day_sql (and helpers using scope_date_expr) to one province / city."""
	prev = getattr(frappe.local, "fv_location_scope", None)
	province = (province or "").strip()
	city = (city or "").strip()
	frappe.local.fv_location_scope = {"province": province, "city": city} if (province or city) else None
	try:
		yield
	finally:
		frappe.local.fv_location_scope = prev


def visit_day_sql(alias: str = "fv") -> str:
	"""Effective visit date per activity type. Last fallback is creation date so IDs always match a report row."""
	return scope_date_expr(_visit_day_case_sql(alias), alias)


def _visit_day_case_sql(alias: str = "fv") -> str:
	a = alias
	return f"""
		CASE
			WHEN {a}.type IN ('Marketing', 'Visits', 'Registration of New Schools') THEN COALESCE({a}.visit_date, DATE({a}.timestamp), DATE({a}.creation))
			WHEN {a}.type = 'M&E' THEN COALESCE({a}.me_visit_date, {a}.me_starting_date, DATE({a}.me_timestamp), DATE({a}.creation))
			WHEN {a}.type IN ('Training', 'Workshop', 'Workshop Conducted', 'Workshop Arranged', 'Teachers Training Meeting') THEN COALESCE({a}.training_date, DATE({a}.training_timestamp), {a}.visit_date, DATE({a}.creation))
			WHEN {a}.type IN ('Meeting', 'Meeting with Ulama and Educationist', 'Internal Meeting') THEN COALESCE({a}.mt_meeting_date, DATE({a}.mt_timestamp), DATE({a}.creation))
			WHEN {a}.type IN (
				'Academic / Other Official Tasks',
				'Academic',
				'Academic Task',
				'Other Official Tasks',
				'Headoffice/ Regional Office/ Out of Station Visit',
				'Other'
			) THEN COALESCE({a}.ot_date, {a}.visit_date, DATE({a}.creation))
			WHEN {a}.type = 'Joint Visit with SME' THEN COALESCE({a}.me_visit_date, {a}.visit_date, DATE({a}.creation))
			WHEN {a}.type IN ('Co-curricular Activity', 'Quiz Arranged') THEN COALESCE({a}.ot_date, {a}.visit_date, {a}.training_date, DATE({a}.creation))
			WHEN {a}.type IN (
				'Enrolment of Participants',
				'Attendance / Registration in One Day / Half day Workshop'
			) THEN COALESCE({a}.training_date, {a}.visit_date, DATE({a}.creation))
			ELSE COALESCE(
				{a}.visit_date, {a}.me_visit_date, {a}.training_date,
				{a}.mt_meeting_date, {a}.ot_date, DATE({a}.creation)
			)
		END
	"""


# Who may open Field Visit at all (DocPerm should match this).
FIELD_VISIT_ACCESS_ROLES = {
	"System Manager",
	"Field Staff",
	"Field Staff Manager",
}

# Explicit users who always get Field Visit (IT / HR support).
FIELD_VISIT_ADMIN_USERS = {
	"farhan.hussain@tif.edu.pk",
	"anas.khan@tif.edu.pk",
}

# Roles that can see every Field Visit (not just own/team).
VIEW_ALL_ROLES = {
	"System Manager",
	"Field Staff Manager",
}

# Only these users may change a submitted Field Visit (Desk + portal).
# Everyone else: create/submit drafts only — no edit after submit.
FIELD_VISIT_SUBMITTED_EDIT_USERS = {
	"Administrator",
	"mothashim@tif.edu.pk",
	"shoaibmohtashim973@gmail.com",
	"farhan.hussain@tif.edu.pk",
	"anwar.khan@tif.edu.pk",
}


def can_access_field_visit(user: str | None = None) -> bool:
	"""True if user is allowed Field Visit module access."""
	user = user or frappe.session.user
	if not user or user == "Guest":
		return False
	if user == "Administrator" or user in FIELD_VISIT_ADMIN_USERS:
		return True
	return bool(set(frappe.get_roles(user)) & FIELD_VISIT_ACCESS_ROLES)


def can_view_all_field_visits(user: str | None = None) -> bool:
	user = user or frappe.session.user
	if user == "Administrator" or user in FIELD_VISIT_ADMIN_USERS:
		return True
	roles = set(frappe.get_roles(user))
	return bool(roles & VIEW_ALL_ROLES)


def can_edit_submitted_field_visit(user: str | None = None) -> bool:
	"""Only Mohtashim / Farhan / Anwar may edit submitted Field Visits."""
	user = (user or frappe.session.user or "").strip()
	if not user or user == "Guest":
		return False
	return user in FIELD_VISIT_SUBMITTED_EDIT_USERS


def _field_visit_docstatus(doc) -> int:
	if doc is None:
		return 0
	if isinstance(doc, str):
		return cint(frappe.db.get_value("Field Visit", doc, "docstatus") or 0)
	return cint(getattr(doc, "docstatus", 0) or 0)


def get_employee_for_user(user: str | None = None) -> dict | None:
	user = user or frappe.session.user
	if not user or user == "Guest":
		return None
	return frappe.db.get_value(
		"Employee",
		{"user_id": user, "status": "Active"},
		["name", "employee_name", "user_id"],
		as_dict=True,
	)


def _append_employee_rows(rows: list[dict], seen: set[str], employee_ids: list[str]):
	for emp_id in employee_ids:
		if not emp_id or emp_id in seen:
			continue
		row = frappe.db.get_value(
			"Employee",
			emp_id,
			["name", "employee_name", "user_id"],
			as_dict=True,
		)
		if row:
			seen.add(row.name)
			rows.append(row)


def _supervisor_field_officer_name(user: str) -> str | None:
	if not frappe.db.exists("DocType", "Field Officer"):
		return None
	return frappe.db.get_value(
		"Field Officer",
		{"user": user, "status": "Active"},
		"name",
	)


def _field_officer_rows(filters: dict, skip_user: str | None = None) -> list[dict]:
	rows = frappe.get_all(
		"Field Officer",
		filters=filters,
		fields=["name", "name1", "employee", "user"],
		order_by="name1 asc",
	)
	officers = []
	seen = set()
	for row in rows:
		if not row.employee or row.employee in seen:
			continue
		emp = frappe.db.get_value(
			"Employee",
			row.employee,
			["name", "employee_name", "user_id", "status"],
			as_dict=True,
		)
		if not emp or emp.status != "Active":
			continue
		user_id = row.user or emp.user_id or ""
		if skip_user and user_id == skip_user:
			continue
		if user_id and not frappe.db.get_value("User", user_id, "enabled"):
			continue
		seen.add(emp.name)
		officers.append(
			{
				"field_officer": row.name,
				"employee": emp.name,
				"employee_name": emp.employee_name or row.name1 or emp.name,
				"user": user_id,
			}
		)
	officers.sort(key=lambda r: (r.get("employee_name") or "").lower())
	return officers


def _supervisor_group_officers() -> list[dict]:
	"""Active Field Officers marked as supervisors (is_group)."""
	if not frappe.db.exists("DocType", "Field Officer"):
		return []
	meta = frappe.get_meta("Field Officer")
	if not meta.has_field("is_group"):
		return []
	return _field_officer_rows({"status": "Active", "is_group": 1})


def get_assigned_field_officers(user: str | None = None) -> list[dict]:
	"""Field employees a user may file an Academic Task for.

	A field supervisor gets themselves plus officers assigned under them.
	A manager who can see all visits gets every active field employee.
	Supervisor-capable users also always get peer supervisors (is_group).
	The logged-in employee's own name is always included when they are Active,
	so supervisors can file Academic / HO / RO visits for themselves.
	"""
	user = user or frappe.session.user
	officers: list[dict] = []
	seen: set[str] = set()

	def _extend(rows: list[dict]):
		for row in rows:
			emp = row.get("employee")
			if not emp or emp in seen:
				continue
			seen.add(emp)
			officers.append(row)

	supervisor_fo = _supervisor_field_officer_name(user)
	if supervisor_fo:
		# Supervisor themselves (Name of Staff) + team under them
		_extend(_field_officer_rows({"name": supervisor_fo, "status": "Active"}))
		_extend(
			_field_officer_rows(
				{"parent_field_officer": supervisor_fo, "status": "Active"},
				skip_user=user,
			)
		)
	elif can_view_all_field_visits(user):
		_extend(_field_officer_rows({"status": "Active"}))

	# Peer supervisors (e.g. M. Adnan Munir) for anyone who can file supervisor-only tasks
	from tif_customization.tif_customization.field_visit_supervisor_only import (
		can_manage_supervisor_only_field_visits,
	)

	if can_manage_supervisor_only_field_visits(user) or can_view_all_field_visits(user):
		_extend(_supervisor_group_officers())
		if can_view_all_field_visits(user):
			_extend(_field_officer_rows({"status": "Active"}))

	# Always include logged-in Active employee (e.g. SME Manager without Field Officer row)
	me = get_employee_for_user(user)
	if me and me.name not in seen:
		officers.insert(
			0,
			{
				"field_officer": "",
				"employee": me.name,
				"employee_name": me.employee_name or me.name,
				"user": user,
				"is_supervisor": 0,
			},
		)
		seen.add(me.name)

	# Flag supervisors for UI labels
	supervisor_emps = {r["employee"] for r in _supervisor_group_officers()}
	for row in officers:
		row["is_supervisor"] = 1 if row.get("employee") in supervisor_emps else 0

	officers.sort(
		key=lambda r: (
			0 if me and r.get("employee") == me.name else 1,
			0 if r.get("is_supervisor") else 1,
			(r.get("employee_name") or "").lower(),
		)
	)
	return officers


def _field_supervisor_subordinate_employees(user: str) -> list[str]:
	"""Active employees under this user's Field Officer record (Field Supervisor link)."""
	supervisor_fo = _supervisor_field_officer_name(user)
	if not supervisor_fo:
		return []

	return frappe.get_all(
		"Field Officer",
		filters={"parent_field_officer": supervisor_fo, "status": "Active"},
		pluck="employee",
	) or []


def get_team_employee_rows(user: str | None = None, include_self: bool = True) -> list[dict]:
	"""Employees in scope: self + field team (Field Supervisor) or HR direct reports."""
	user = user or frappe.session.user
	me = get_employee_for_user(user)
	if not me:
		return []

	rows = []
	seen = set()
	if include_self:
		rows.append(me)
		seen.add(me.name)

	field_team = _field_supervisor_subordinate_employees(user)
	if field_team:
		_append_employee_rows(rows, seen, field_team)
		# Inactive subordinates for historical visit visibility
		supervisor_fo = frappe.db.get_value(
			"Field Officer",
			{"user": user, "status": "Active"},
			"name",
		)
		if supervisor_fo:
			inactive = frappe.get_all(
				"Field Officer",
				filters={"parent_field_officer": supervisor_fo, "status": ("!=", "Active")},
				pluck="employee",
			)
			_append_employee_rows(rows, seen, inactive)
		return rows

	for status_filter in (
		{"reports_to": me.name, "status": "Active"},
		{"reports_to": me.name, "status": ("!=", "Active")},
	):
		for row in frappe.get_all(
			"Employee",
			filters=status_filter,
			fields=["name", "employee_name", "user_id"],
			order_by="employee_name asc",
		):
			if row.name in seen:
				continue
			seen.add(row.name)
			rows.append(row)
	return rows


def _name_variants(employee_name: str) -> set[str]:
	"""Expand messy visit_by spellings used in Field Visit."""
	if not employee_name:
		return set()
	name = " ".join(employee_name.split())
	variants = {name, name.lower(), name.title()}

	parts = [p for p in re.split(r"\s+", name) if p]
	if not parts:
		return variants

	# Initials + last: M Ajmal, M.Ajmal, M. Ajmal
	if len(parts) >= 2:
		first, last = parts[0], parts[-1]
		ini = first[0]
		variants.update(
			{
				f"{ini} {last}",
				f"{ini}.{last}",
				f"{ini}. {last}",
				f"{ini}{last}",
				f"{first} {last}",
				"".join(parts),  # AbdulKabeer
				".".join(parts),  # Abdul.Kabeer
			}
		)
		# Nazim Uddin → Nazim Ud Din style
		if last.lower() in {"uddin", "uddeen"}:
			variants.add(f"{' '.join(parts[:-1])} Ud Din")
			variants.add(f"{' '.join(parts[:-1])} Ud din")

	# Compact no-space / lowercase email-ish
	compact = re.sub(r"[^A-Za-z]", "", name)
	if compact:
		variants.add(compact)
		variants.add(compact.lower())

	return {v.strip() for v in variants if v and v.strip()}


STAFF_MATCH_FIELDS = (
	"owner",
	"visit_by",
	"me_visit_by",
	"mt_visit_by",
	"training_entry_filled_by",
	"training_trainer_name",
)


def expand_staff_tokens(staff: str) -> list[str]:
	"""Turn a filter value (name or email) into every spelling used on Field Visit."""
	staff = (staff or "").strip()
	if not staff:
		return []
	tokens = {staff, staff.lower()}
	tokens.update(_name_variants(staff))

	emp = None
	if "@" in staff:
		emp = frappe.db.get_value(
			"Employee",
			{"user_id": staff},
			["name", "employee_name", "user_id"],
			as_dict=True,
		)
	if not emp and frappe.db.exists("Employee", staff):
		emp = frappe.db.get_value(
			"Employee",
			staff,
			["name", "employee_name", "user_id"],
			as_dict=True,
		)
	if not emp:
		emp = frappe.db.get_value(
			"Employee",
			{"employee_name": staff},
			["name", "employee_name", "user_id"],
			as_dict=True,
		)
	if not emp and frappe.db.exists("DocType", "Field Officer"):
		fo = frappe.db.get_value(
			"Field Officer",
			{"name1": staff},
			["employee", "user"],
			as_dict=True,
		) or frappe.db.get_value(
			"Field Officer",
			staff,
			["employee", "user"],
			as_dict=True,
		)
		if fo:
			if fo.get("user"):
				tokens.add(fo.user)
			if fo.get("employee"):
				emp = frappe.db.get_value(
					"Employee",
					fo.employee,
					["name", "employee_name", "user_id"],
					as_dict=True,
				)
	if emp:
		if emp.get("name"):
			tokens.add(emp.name)
		if emp.get("user_id"):
			tokens.add(emp.user_id)
		if emp.get("employee_name"):
			tokens.update(_name_variants(emp.employee_name))

	return sorted({t.strip() for t in tokens if t and str(t).strip()})


def staff_match_sql(alias: str = "fv", param: str = "staff_tokens") -> str:
	"""Match any staff field independently (do not COALESCE — that hides owner email)."""
	parts = [f"LOWER(TRIM(IFNULL({alias}.`{field}`, ''))) IN %({param})s" for field in STAFF_MATCH_FIELDS]
	return "(" + " OR ".join(parts) + ")"


def staff_is_in_team(staff: str, user: str | None = None) -> bool:
	allowed = {v.lower() for v in get_team_match_values(user)}
	if not allowed:
		return False
	return any((t or "").lower() in allowed for t in expand_staff_tokens(staff))


def get_team_owners(user: str | None = None) -> list[str]:
	"""User IDs (emails) that own Field Visits for this lead's team."""
	user = user or frappe.session.user
	owners = {user}
	for row in get_team_employee_rows(user):
		if row.get("user_id"):
			owners.add(row["user_id"])
	return sorted(owners)


def get_team_match_values(user: str | None = None) -> list[str]:
	"""Values that may appear on Field Visit staff/owner fields for this lead's team."""
	values = set(get_team_owners(user))
	user = user or frappe.session.user

	for row in get_team_employee_rows(user):
		if row.get("name"):
			values.add(row["name"])
		if row.get("employee_name"):
			values.update(_name_variants(row["employee_name"]))
		if row.get("user_id"):
			values.add(row["user_id"])

	return sorted({v for v in values if v})


def get_permission_query_conditions(user: str | None = None) -> str | None:
	"""Restrict Field Visit list/query to own + team visits for field leads/staff."""
	user = user or frappe.session.user
	if not can_access_field_visit(user):
		return "1=0"
	if can_view_all_field_visits(user):
		return None

	owners = get_team_owners(user)
	names = get_team_match_values(user)
	if not owners and not names:
		return f"(`tabField Visit`.owner = {frappe.db.escape(user)})"

	parts = []
	if owners:
		owner_sql = ", ".join(frappe.db.escape(o) for o in owners)
		parts.append(f"`tabField Visit`.owner IN ({owner_sql})")

	if names:
		name_sql = ", ".join(frappe.db.escape(n) for n in names)
		# Match each staff text field independently (do NOT COALESCE — short
		# names like "M Ajmal" would hide the real owner email otherwise).
		for field in (
			"visit_by",
			"me_visit_by",
			"mt_visit_by",
			"training_entry_filled_by",
			"training_trainer_name",
		):
			parts.append(f"TRIM(IFNULL(`tabField Visit`.`{field}`, '')) IN ({name_sql})")

	return "(" + " OR ".join(parts) + ")"


def has_permission(doc, ptype: str = "read", user: str | None = None) -> bool:
	user = user or frappe.session.user
	if not can_access_field_visit(user):
		return False

	# Field Officers: read submitted OK; no write/cancel/delete/amend on already-submitted docs.
	# Important: during submit(), Frappe sets in-memory docstatus=1 before checking write —
	# use DB docstatus so the draft→submit transition is still allowed for Field Staff.
	mutating = ptype in ("write", "cancel", "delete", "amend")
	if mutating and not can_edit_submitted_field_visit(user):
		name = doc if isinstance(doc, str) else getattr(doc, "name", None)
		db_status = 0
		if name and frappe.db.exists("Field Visit", name):
			db_status = cint(frappe.db.get_value("Field Visit", name, "docstatus") or 0)
		elif _field_visit_docstatus(doc) >= 1:
			# No DB row / new doc already marked submitted — treat as locked.
			db_status = _field_visit_docstatus(doc)
		if db_status >= 1:
			return False

	if can_view_all_field_visits(user):
		return True

	owners = {o.lower() for o in get_team_owners(user)}
	owner = (getattr(doc, "owner", None) or "").strip().lower()
	if isinstance(doc, str):
		owner = (frappe.db.get_value("Field Visit", doc, "owner") or "").strip().lower()
	if owner and owner in owners:
		return True

	values = {v.lower() for v in get_team_match_values(user)}
	if isinstance(doc, str):
		row = frappe.db.get_value(
			"Field Visit",
			doc,
			[
				"visit_by",
				"me_visit_by",
				"mt_visit_by",
				"training_entry_filled_by",
				"training_trainer_name",
			],
			as_dict=True,
		) or {}
		for field in (
			"visit_by",
			"me_visit_by",
			"mt_visit_by",
			"training_entry_filled_by",
			"training_trainer_name",
		):
			c = row.get(field)
			if c and str(c).strip().lower() in values:
				return True
		return False

	for field in (
		"visit_by",
		"me_visit_by",
		"mt_visit_by",
		"training_entry_filled_by",
		"training_trainer_name",
	):
		c = getattr(doc, field, None)
		if c and str(c).strip().lower() in values:
			return True
	return False


def apply_team_scope_to_conditions(conditions: list, params: dict, alias: str = "fv", user: str | None = None):
	"""Append SQL team-scope condition for report queries (non-view-all users)."""
	user = user or frappe.session.user
	if can_view_all_field_visits(user):
		return

	owners = get_team_owners(user)
	names = get_team_match_values(user)
	if not owners:
		conditions.append(f"{alias}.owner = %(scope_user)s")
		params["scope_user"] = user
		return

	params["scope_user"] = user
	params["team_owners"] = tuple(owners)
	params["team_names"] = tuple(names) if names else ("__none__",)

	parts = [f"{alias}.owner IN %(team_owners)s"]
	for field in (
		"visit_by",
		"me_visit_by",
		"mt_visit_by",
		"training_entry_filled_by",
		"training_trainer_name",
	):
		parts.append(f"TRIM(IFNULL({alias}.`{field}`, '')) IN %(team_names)s")

	conditions.append("(" + " OR ".join(parts) + ")")


@frappe.whitelist()
def get_my_field_team():
	"""API for report filters: list staff the current user may monitor."""
	user = frappe.session.user
	if can_view_all_field_visits(user):
		employees = frappe.get_all(
			"Employee",
			filters={"status": "Active"},
			fields=["name", "employee_name", "user_id"],
			order_by="employee_name asc",
			limit_page_length=500,
		)
		return {
			"view_all": 1,
			"team": [
				{
					"employee": e.name,
					"employee_name": e.employee_name,
					"user_id": e.user_id,
					"label": e.employee_name or e.user_id or e.name,
				}
				for e in employees
				if e.user_id or e.employee_name
			],
		}

	team = get_team_employee_rows(user, include_self=True)
	# Active first for filter dropdown
	active = [e for e in team if True]
	return {
		"view_all": 0,
		"team": [
			{
				"employee": e.get("name"),
				"employee_name": e.get("employee_name"),
				"user_id": e.get("user_id"),
				"label": e.get("employee_name") or e.get("user_id") or e.get("name"),
			}
			for e in active
		],
	}
