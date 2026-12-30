# Copyright (c) 2026, TIF Customization and contributors
# License: MIT
"""Onsite sessions from the Teacher Training Dashboard source (Upcoming Training) run by SMEs."""

from __future__ import annotations

import re

import frappe
from frappe.utils import cint, getdate, today

ONSITE_MODES = ("onsite", "in-person", "in person")

_HONORIFICS = {
	"mr", "mrs", "ms", "miss", "sir", "madam", "dr", "sahab", "sahib", "saheb", "sb",
	"maulana", "molana", "moulana", "mowlana", "qari", "mufti",
}
_MUHAMMAD = {"m", "muhammad", "mohammad", "mohammed", "muhammed", "mohd", "mohamad", "muhamad"}
_SYED = {"s", "syed", "sayed", "sayyed"}
_SPELLINGS = {"rehman": "rahman", "kabir": "kabeer"}

# Trainer spellings on the schedule that normalization alone cannot resolve → Employee ID.
TRAINER_ALIASES = {
	"jalaluddin": "HR-EMP-00037",  # "Maulana Jalaluddin Sahib" → M. Jalaluddin
}

_PROVINCES = {
	p.lower(): p
	for p in (
		"Punjab",
		"Sindh",
		"Khyber Pakhtunkhwa",
		"Balochistan",
		"Azad Jammu & Kashmir",
		"Gilgit-Baltistan",
		"Islamabad Capital Territory",
	)
}


def trainer_key(name):
	"""Comparable form of a person's name, ignoring titles and common spelling variants.

	"Mr. Adnan Munir" and "M. Adnan Munir" both give "adnanmunir". A leading
	Muhammad / Syed is dropped only when two or more name parts remain, so
	"Tayyiba Zahid" never matches "Muhammad Zahid".
	"""
	text = re.sub(r"[^a-z0-9]+", " ", (name or "").lower())
	# Jalal-Ud-Din / Jalal Uddin / Jalaluddeen → jalaluddin
	text = re.sub(r"\b([a-z]+?) ?u[dlr]? ?d(?:in|een)\b", r"\1uddin", text)
	parts = [_SPELLINGS.get(p, p) for p in text.split() if p not in _HONORIFICS]
	if parts and parts[0] in _MUHAMMAD | _SYED:
		if len(parts) >= 3:
			parts = parts[1:]
		else:
			parts[0] = "muhammad" if parts[0] in _MUHAMMAD else "syed"
	return "".join(parts)


def _staff_names(staff_rows):
	"""Real names per staff key: Employee, User and Field Officer names."""
	users = [s["user_id"] for s in staff_rows if s.get("user_id")]
	full_names = {}
	if users:
		full_names = dict(
			frappe.get_all("User", filters={"name": ["in", users]}, fields=["name", "full_name"], as_list=True)
		)
	officers = frappe.get_all(
		"Field Officer", filters={"status": "Active"}, fields=["name", "name1", "employee", "user"]
	)
	out = {}
	for s in staff_rows:
		user = s.get("user_id")
		names = {s.get("employee_name")}
		full_name = (full_names.get(user) or "").strip()
		# A bare first name on the User record ("Fida") is too loose to match on.
		if len(full_name.split()) > 1:
			names.add(full_name)
		for fo in officers:
			if (
				fo.name == s["key"]
				or (s.get("employee") and fo.employee == s["employee"])
				or (user and fo.user == user)
			):
				names.update((fo.name, fo.name1))
		out[s["key"]] = {n for n in names if n}
	return out


def build_trainer_index(staff_rows):
	index = {}
	for key, names in _staff_names(staff_rows).items():
		for name in names:
			norm = trainer_key(name)
			if norm:
				# Two people with the same name: attribute to neither.
				index[norm] = key if index.get(norm, key) == key else None
	keys = {s["key"] for s in staff_rows}
	for alias, key in TRAINER_ALIASES.items():
		if key in keys:
			index[alias] = key
	return index


def _session_province(city, city_province, staff):
	if city.lower() in _PROVINCES:
		return _PROVINCES[city.lower()]
	return (city_province or "").strip() or (staff.get("fo_province") or "").strip()


def _person(name, phone, email, institute):
	return {
		"name": (name or "").strip(),
		"contact": " · ".join(x.strip() for x in (phone, email) if (x or "").strip()),
		"institute": (institute or "").strip(),
	}


def _session_people(rows, from_date, to_date, today_d):
	"""Participants per session, counted the way the Teacher Training Dashboard counts them.

	Each session takes the larger of its recorded attendance and the Field Visit
	attendees the dashboard attaches to it. Returns {session: (count, [people])}.
	"""
	from tif_customization.tif_customization.page.teacher_training_dashboard.teacher_training_dashboard import (
		_field_visit_participants,
		_session_for_fv_attendee,
		_status,
	)

	if not rows:
		return {}
	names = tuple(r.name for r in rows)
	marked, present = set(), {}
	if frappe.db.table_exists("Upcoming Training Attendance"):
		for a in frappe.db.sql(
			"""
			SELECT parent, participant_name, phone, email, institute, attendance_status
			FROM `tabUpcoming Training Attendance`
			WHERE parent IN %(names)s
			ORDER BY parent, idx
			""",
			{"names": names},
			as_dict=True,
		):
			marked.add(a.parent)
			if (a.attendance_status or "").lower() == "present":
				present.setdefault(a.parent, []).append(
					_person(a.participant_name, a.phone, a.email, a.institute)
				)

	# Matching depends on every session held that day, including online and non-SME ones.
	days = {str(r.training_date) for r in rows}
	attendees = [
		a
		for a in _field_visit_participants(from_date, to_date)
		if str(a.training_date or "")[:10] in days
	]
	from_visits = {}
	if attendees:
		same_days = [
			{"name": s.name, "date": str(s.training_date), "trainer": " ".join((s.trainer_name or "").split())}
			for s in frappe.db.sql(
				"""
				SELECT name, training_date, schedule_status, trainer_name
				FROM `tabUpcoming Training`
				WHERE IFNULL(docstatus, 0) < 2 AND training_date IN %(days)s
				ORDER BY training_date, training_time
				""",
				{"days": tuple({str(a.training_date)[:10] for a in attendees})},
				as_dict=True,
			)
			if _status(s, today_d) != "cancelled"
		]
		for a in attendees:
			hit = _session_for_fv_attendee(a, same_days)
			if hit:
				from_visits.setdefault(hit["name"], []).append(
					_person(a.attendee_name, a.contact_number, a.email, a.school_organization)
				)

	out = {}
	for r in rows:
		people = present.get(r.name, [])
		count = len(people) if r.name in marked else cint(r.attendance_count)
		visits = from_visits.get(r.name, [])
		out[r.name] = (len(visits), visits) if len(visits) > count else (count, people)
	return out


def get_sme_onsite_sessions(staff_rows, from_date, to_date, province=None, city=None):
	"""Non-cancelled onsite sessions (all departments) whose trainer is on `staff_rows`."""
	if not staff_rows or not frappe.db.table_exists("Upcoming Training"):
		return []
	from tif_customization.tif_customization.page.teacher_training_dashboard.teacher_training_dashboard import (
		_customer_titles,
		_program_group,
		_school_label,
		_status,
	)

	rows = frappe.db.sql(
		"""
		SELECT u.name, u.type, u.training_date, u.schedule_status, u.training_type,
			u.workshop_topic, u.program, u.mode_of_training, u.school_name, u.tag_school,
			u.city, u.department_training, u.trainer_name, u.attendance_count,
			c.province AS city_province
		FROM `tabUpcoming Training` u
		LEFT JOIN `tabCity` c ON c.name = u.city
		WHERE IFNULL(u.docstatus, 0) < 2
			AND u.training_date BETWEEN %(from_date)s AND %(to_date)s
			AND LOWER(TRIM(IFNULL(u.mode_of_training, ''))) IN %(modes)s
			AND IFNULL(TRIM(u.trainer_name), '') != ''
		ORDER BY u.training_date DESC, u.training_time DESC
		""",
		{"from_date": from_date, "to_date": to_date, "modes": ONSITE_MODES},
		as_dict=True,
	)

	index = build_trainer_index(staff_rows)
	by_key = {s["key"]: s for s in staff_rows}
	province = (province or "").strip().lower()
	city = (city or "").strip().lower()
	today_d = getdate(today())

	matched = []
	for r in rows:
		staff = by_key.get(index.get(trainer_key(r.trainer_name)))
		if not staff:
			continue
		status = _status(r, today_d)
		if status == "cancelled":
			continue
		r_city = (r.city or "").strip()
		r_province = _session_province(r_city, r.city_province, staff)
		if (city and r_city.lower() != city) or (province and r_province.lower() != province):
			continue
		matched.append((r, staff, status, r_city, r_province))

	titles = _customer_titles([m[0].tag_school for m in matched])
	people = _session_people([m[0] for m in matched], from_date, to_date, today_d)
	can_open = frappe.has_permission("Upcoming Training", "read")
	return [
		{
			"name": r.name,
			"date": str(r.training_date),
			"sme": " ".join((staff.get("employee_name") or staff["key"]).split()),
			"topic": _program_group(r),
			"school": _school_label(r, titles),
			"city": r_city,
			"province": r_province,
			"department": (r.department_training or "").strip(),
			"status": status.replace("_", " ").title(),
			"participants": people[r.name][0],
			"attendees": people[r.name][1],
			"url": f"/app/upcoming-training/{r.name}" if can_open else "",
		}
		for r, staff, status, r_city, r_province in matched
	]
