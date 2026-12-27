"""Assign each Field Visit to one officer for SME KPI scoring.

Visibility permissions continue to use the broader staff matching rules.
"""

from __future__ import annotations

import time
from collections import defaultdict

import frappe

from tif_customization.tif_customization.field_visit_permissions import (
	STAFF_MATCH_FIELDS,
	_name_variants,
	staff_match_sql,
)

TRAINING_TYPES = (
	"Training",
	"Workshop",
	"Workshop Conducted",
	"Workshop Arranged",
	"Teachers Training Meeting",
)


def _norm(value) -> str:
	return str(value or "").strip().lower()


def priority_fields(vtype: str) -> list[str]:
	if vtype == "M&E":
		first = ["me_visit_by", "visit_by", "owner"]
	elif vtype in ("Meeting", "Meeting with Ulama and Educationist", "Internal Meeting"):
		first = ["mt_visit_by", "visit_by", "owner"]
	elif vtype in TRAINING_TYPES:
		# Same order as the SME summary: the trainer receives credit first.
		first = ["training_trainer_name", "visit_by", "training_entry_filled_by", "owner"]
	else:
		first = ["visit_by", "me_visit_by", "mt_visit_by", "owner"]
	return first + [f for f in STAFF_MATCH_FIELDS if f not in first]


def _build():
	people = []
	officers = []
	if frappe.db.exists("DocType", "Field Officer"):
		officers = frappe.get_all(
			"Field Officer",
			fields=["name", "name1", "user", "employee", "status"],
			order_by="name asc",
		)
	employees = frappe.get_all(
		"Employee",
		filters={"designation": "School Marketing Executive", "status": "Active"},
		fields=["name", "employee_name", "user_id"],
	)
	linked = [o.employee for o in officers if o.employee]
	if linked:
		known = {e.name for e in employees}
		employees += frappe.get_all(
			"Employee",
			filters={"name": ["in", list(set(linked) - known)] or [""]},
			fields=["name", "employee_name", "user_id"],
		)
	emp_by_id = {e.name: e for e in employees}
	emp_by_user = {_norm(e.user_id): e for e in employees if e.user_id}

	for o in officers:
		emp = emp_by_id.get(o.employee) or emp_by_user.get(_norm(o.user))
		people.append(
			{
				"ids": [o.user, o.employee, emp.name if emp else None, emp.user_id if emp else None],
				"names": [o.name1, emp.employee_name if emp else None],
				"fallback": "fo:" + o.name,
			}
		)
	for e in employees:
		people.append(
			{
				"ids": [e.user_id, e.name],
				"names": [e.employee_name],
				"fallback": "emp:" + e.name,
			}
		)

	parent = list(range(len(people)))

	def find(i):
		while parent[i] != i:
			parent[i] = parent[parent[i]]
			i = parent[i]
		return i

	seen = {}
	for i, p in enumerate(people):
		for value in p["ids"]:
			key = _norm(value)
			if not key:
				continue
			if key in seen:
				parent[find(i)] = find(seen[key])
			else:
				seen[key] = i

	users = {_norm(v) for p in people for v in p["ids"] if v and "@" in str(v)}
	full_names = {}
	if users:
		for u in frappe.get_all("User", filters={"name": ["in", list(users)]}, fields=["name", "full_name"]):
			full_names[_norm(u.name)] = u.full_name

	tokens = defaultdict(set)
	for i, p in enumerate(people):
		group = find(i)
		for value in p["ids"]:
			if _norm(value):
				tokens[group].add(_norm(value))
		names = list(p["names"])
		for value in p["ids"]:
			if _norm(value) in full_names:
				names.append(full_names[_norm(value)])
		for name in names:
			if _norm(name):
				tokens[group].add(_norm(name))
				tokens[group].update(_norm(v) for v in _name_variants(name))

	all_index = defaultdict(set)
	for group, values in tokens.items():
		for value in values:
			all_index[value].add(group)
	# Ambiguous generated aliases must not create a conflict between officers.
	index = {value: next(iter(groups)) for value, groups in all_index.items() if len(groups) == 1}

	conflicts = {}
	fields = ", ".join(f"`{f}`" for f in STAFF_MATCH_FIELDS)
	rows = frappe.db.sql(
		f"SELECT name, type, {fields} FROM `tabField Visit` WHERE docstatus < 2",
		as_dict=True,
	)
	for row in rows:
		matched = set()
		for field in STAFF_MATCH_FIELDS:
			group = index.get(_norm(row.get(field)))
			if group is not None:
				matched.add(group)
		if len(matched) < 2:
			continue
		for field in priority_fields(row.get("type") or ""):
			group = index.get(_norm(row.get(field)))
			if group is not None:
				conflicts[row.name] = {
					"credited": group,
					"matched": matched,
				}
				break

	return {"conflicts": conflicts, "index": index, "tokens": dict(tokens), "all_index": dict(all_index)}


def get_attribution():
	cached = getattr(frappe.local, "sme_kpi_attribution", None)
	now = time.monotonic()
	if cached and cached[0] == frappe.local.site and now - cached[1] < 15:
		return cached[2]
	data = _build()
	frappe.local.sme_kpi_attribution = (frappe.local.site, now, data)
	return data


def requested_groups(tokens, data=None) -> set:
	data = data or get_attribution()
	groups = set()
	for token in tokens or []:
		group = data["index"].get(_norm(token))
		if group is not None:
			groups.add(group)
	return groups


def kpi_staff_match_sql(tokens, alias: str | None = "fv", param: str = "staff_tokens") -> str:
	"""Match staff, excluding visits whose KPI credit belongs to another officer."""
	if alias:
		base = staff_match_sql(alias, param)
		prefix = f"{alias}."
	else:
		base = "(" + " OR ".join(
			f"LOWER(TRIM(IFNULL(`{field}`, ''))) IN %({param})s" for field in STAFF_MATCH_FIELDS
		) + ")"
		prefix = "`tabField Visit`."

	data = get_attribution()
	groups = requested_groups(tokens, data)
	excluded = []
	for name, conflict in data["conflicts"].items():
		if conflict["credited"] not in groups and (conflict["matched"] & groups):
			excluded.append(name)
	if not excluded:
		return base
	values = ", ".join(frappe.db.escape(name) for name in sorted(excluded))
	return f"({base} AND {prefix}`name` NOT IN ({values}))"
