"""Working days for SME KPI targets, based on each employee's own HR calendar.

Weekly offs come from the Holiday List on the employee's Shift Assignment (the
same source attendance uses), then the Employee's Holiday List. Days before
joining or after leaving are not counted.
"""

from __future__ import annotations

import json
import time
from collections import Counter
from datetime import timedelta

import frappe
from frappe.utils import cint, getdate, today

SUNDAY = 6
CACHE_SECONDS = 60


def _cache():
	now = time.monotonic()
	cached = getattr(frappe.local, "sme_kpi_calendar", None)
	if cached and cached[0] == frappe.local.site and now - cached[1] < CACHE_SECONDS:
		return cached[2]
	data = {"lists": {}, "employees": {}, "names": {}}
	frappe.local.sme_kpi_calendar = (frappe.local.site, now, data)
	return data


def _holiday_list(name):
	if not name:
		return None
	lists = _cache()["lists"]
	if name in lists:
		return lists[name]
	row = frappe.db.get_value("Holiday List", name, ["from_date", "to_date"], as_dict=True)
	info = None
	if row and row.from_date and row.to_date:
		offs, holidays = set(), set()
		for day, weekly in frappe.db.sql(
			"SELECT holiday_date, IFNULL(weekly_off, 0) FROM `tabHoliday` WHERE parent = %s", name
		):
			if day:
				(offs if cint(weekly) else holidays).add(getdate(day))
		start, end = getdate(row.from_date), getdate(row.to_date)
		weeks = max(1, ((end - start).days + 1) / 7)
		counts = Counter(day.weekday() for day in offs)
		pattern = {wd for wd, n in counts.items() if n >= weeks / 2} | {SUNDAY}
		info = {"name": name, "start": start, "end": end, "offs": offs, "holidays": holidays, "pattern": pattern}
	lists[name] = info
	return info


def _covers(info, day):
	return bool(info) and info["start"] <= day <= info["end"]


def _deactivated_on(employee):
	"""Date the Employee was last moved away from Active, from the change history."""
	for created, data in frappe.db.sql(
		"""
		SELECT creation, data FROM `tabVersion`
		WHERE ref_doctype = 'Employee' AND docname = %s AND data LIKE %s
		ORDER BY creation DESC
		""",
		(employee, '%"status"%'),
	):
		try:
			changes = json.loads(data or "{}").get("changed") or []
		except ValueError:
			continue
		for change in changes:
			if len(change) >= 3 and change[0] == "status":
				return getdate(created) if change[2] != "Active" else None
	return None


def _employee(employee):
	employees = _cache()["employees"]
	if employee in employees:
		return employees[employee]
	row = frappe.db.get_value(
		"Employee",
		employee,
		["status", "date_of_joining", "relieving_date", "holiday_list", "default_shift"],
		as_dict=True,
	)
	info = None
	if row:
		departed = (row.status or "Active") != "Active"
		last_day = getdate(row.relieving_date) if row.relieving_date else None
		never = False
		if departed and not last_day:
			changed = _deactivated_on(employee)
			if changed:
				last_day = changed - timedelta(days=1)
			else:
				never = True
		if not departed:
			last_day = None

		shifts = []
		if frappe.db.table_exists("Shift Assignment"):
			for start, end, holiday_list in frappe.db.sql(
				"""
				SELECT sa.start_date, sa.end_date, st.holiday_list
				FROM `tabShift Assignment` sa
				INNER JOIN `tabShift Type` st ON st.name = sa.shift_type
				WHERE sa.employee = %s AND sa.docstatus = 1
				ORDER BY (sa.status = 'Active') DESC, sa.start_date DESC
				""",
				employee,
			):
				shifts.append((getdate(start), getdate(end) if end else None, _holiday_list(holiday_list)))
		default_shift = (
			_holiday_list(frappe.db.get_value("Shift Type", row.default_shift, "holiday_list"))
			if row.default_shift
			else None
		)
		info = {
			"departed": departed,
			"first_day": getdate(row.date_of_joining) if row.date_of_joining else None,
			"last_day": last_day,
			"never": never,
			"shifts": shifts,
			"fallbacks": [x for x in (_holiday_list(row.holiday_list), default_shift) if x],
		}
	employees[employee] = info
	return info


def _calendar_for(info, day):
	"""Return (holiday list, exact) for one day."""
	shift_list = None
	for start, end, holiday_list in info["shifts"]:
		if start <= day and (not end or day <= end):
			shift_list = holiday_list
			break
	for candidate in (shift_list, *info["fallbacks"]):
		if _covers(candidate, day):
			return candidate, True
	known = [x for x in (shift_list, *info["fallbacks"]) if x]
	if not known:
		known = [x for _s, _e, x in info["shifts"] if x]
	if not known:
		return None, False
	nearest = min(known, key=lambda x: min(abs((day - x["start"]).days), abs((day - x["end"]).days)))
	return nearest, False


def kpi_employee(employee=None, officer_name=None, user=None):
	"""Employee whose calendar applies. Unlinked officers resolve to a former employee of the same name."""
	if employee:
		return employee
	name = (officer_name or "").strip()
	if not name:
		return None
	names = _cache()["names"]
	key = (name.lower(), (user or "").lower())
	if key not in names:
		found = frappe.db.get_value("Employee", {"user_id": user}, "name") if user else None
		if not found:
			matches = frappe.get_all("Employee", filters={"employee_name": name}, fields=["name", "status"], limit=2)
			if len(matches) == 1 and matches[0].status == "Left":
				found = matches[0].name
		names[key] = found
	return names[key]


def is_departed(employee):
	info = _employee(employee) if employee else None
	return bool(info and info["departed"])


def _team_calendar(day):
	"""Calendar used by most active Field Officers, for report-level totals."""
	cache = _cache()
	if "team" not in cache:
		cache["team"] = [
			info
			for info in (
				_employee(e)
				for e in frappe.get_all(
					"Field Officer", filters={"status": "Active", "employee": ["is", "set"]}, pluck="employee"
				)
			)
			if info and not info["departed"]
		]
		cache["team_days"] = {}
	if day not in cache["team_days"]:
		votes, options = Counter(), {}
		for info in cache["team"]:
			cal, exact = _calendar_for(info, day)
			if cal:
				votes[(cal["name"], exact)] += 1
				options[(cal["name"], exact)] = cal
		if votes:
			best = max(votes, key=lambda k: (votes[k], k[0]))
			cache["team_days"][day] = (options[best], best[1])
		else:
			cache["team_days"][day] = (None, False)
	return cache["team_days"][day]


def working_days_info(from_date, to_date, employee=None, cutoff_today=True):
	from tif_customization.tif_customization.doctype.reporting.reporting import (
		_gazetted_holiday_dates,
		_leave_dates_by_employee,
	)

	start, end = getdate(from_date), getdate(to_date)
	if cutoff_today:
		end = min(end, getdate(today()))
	result = {
		"working_days": 0,
		"calendar_days": 0,
		"sundays": 0,
		"weekly_offs": 0,
		"gazetted": 0,
		"leave_days": 0,
		"outside_employment": 0,
		"departed": 0,
		"holiday_list": "",
		"employee": employee,
	}
	info = _employee(employee) if employee else None
	if info and info["departed"]:
		result["departed"] = 1
	if start > end:
		return result

	shared_holidays = None
	leave = set()
	if employee:
		leave = (_leave_dates_by_employee(start, end, [employee]) or {}).get(employee) or set()

	day = start
	while day <= end:
		result["calendar_days"] += 1
		if info and (
			info["never"]
			or (info["first_day"] and day < info["first_day"])
			or (info["last_day"] and day > info["last_day"])
		):
			result["outside_employment"] += 1
			day += timedelta(days=1)
			continue

		cal, exact = _calendar_for(info, day) if info else _team_calendar(day)
		if cal:
			result["holiday_list"] = cal["name"]
		weekday = day.weekday()
		if exact:
			off = weekday == SUNDAY or day in cal["offs"]
			holiday = day in cal["holidays"]
		else:
			off = weekday in (cal["pattern"] if cal else {SUNDAY})
			if shared_holidays is None:
				shared_holidays = _gazetted_holiday_dates(start, end)
			holiday = day in shared_holidays

		if off:
			result["weekly_offs"] += 1
			if weekday == SUNDAY:
				result["sundays"] += 1
		elif holiday:
			result["gazetted"] += 1
		elif day in leave:
			result["leave_days"] += 1
		else:
			result["working_days"] += 1
		day += timedelta(days=1)
	return result


def working_days_note(info):
	"""Short explanation of how working days were reached."""
	info = info or {}
	parts = [f"{cint(info.get('calendar_days'))} days"]
	for key, label in (
		("weekly_offs", "weekly off"),
		("gazetted", "holiday"),
		("leave_days", "leave"),
		("outside_employment", "outside employment"),
	):
		if cint(info.get(key)):
			parts.append(f"{cint(info.get(key))} {label}")
	note = parts[0] + (" less " + ", ".join(parts[1:]) if len(parts) > 1 else "")
	if info.get("holiday_list"):
		note += f" ({info['holiday_list']})"
	return note
