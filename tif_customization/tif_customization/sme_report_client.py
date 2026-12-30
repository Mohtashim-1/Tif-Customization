# Copyright (c) 2026, TIF Customization and contributors
# License: MIT
"""Keep browsers from running an outdated SME and Supervisor Report script."""

from __future__ import annotations

import hashlib
import os

import frappe
from frappe import _
from frappe.utils import cint, getdate, today

PAGE = "sme-summary-report-copy"
# Bump together with SME_REPORT_CLIENT_BUILD in sme_summary_report_copy.js.
CLIENT_BUILD = 2


def script_version():
	"""Short hash of the scripts served for the page."""
	root = frappe.get_app_path("tif_customization")
	digest = hashlib.sha1()
	for path in (
		os.path.join(root, "tif_customization", "page", "sme_summary_report_copy", "sme_summary_report_copy.js"),
		os.path.join(root, "public", "js", "field_visit_drilldown.js"),
	):
		with open(path, "rb") as fh:
			digest.update(fh.read())
	return digest.hexdigest()[:12]


def extend_bootinfo(bootinfo):
	"""Frappe drops a cached page script only when its `modified` value changes."""
	try:
		info = (bootinfo.get("page_info") or {}).get(PAGE)
		if info:
			modified = str(info.get("modified") or "").split("|")[0]
			info["modified"] = f"{modified}|{script_version()}"
	except Exception:
		frappe.log_error(title="SME report script version")


def is_outdated(filters):
	return bool(getattr(frappe.local, "request", None)) and cint(filters.get("client_build")) < CLIENT_BUILD


def prompt_refresh():
	"""Make the next reload fetch a fresh script and ask the user to reload."""
	key = f"sme_report_refresh:{frappe.session.user}"
	if frappe.cache.get_value(key, expires=True):
		return
	frappe.cache.set_value(key, 1, expires_in_sec=60)
	frappe.publish_realtime("version-update", user=frappe.session.user)


def outdated_participants_drilldown(filters, metric=None, staff=None):
	"""Participants for the Outcomes card when an outdated script asks for Field Visits.

	Returns None for every other request.
	"""
	if not isinstance(filters, dict) or not is_outdated(filters):
		return None
	if (metric or filters.get("metric") or "").strip().lower() != "workshop_registration":
		return None
	referer = frappe.get_request_header("Referer") or ""
	if f"/app/{PAGE}" not in referer and not cint(filters.get("sme_roster")):
		return None
	if not frappe.has_permission("Field Visit", "read"):
		return None

	from tif_customization.tif_customization.page.sme_summary_report_copy.sme_summary_report_copy import (
		_fiscal_year_start,
		_get_sme_staff,
	)
	from tif_customization.tif_customization.sme_training_sessions import get_sme_onsite_sessions

	day = getdate(today())
	fy_from = getdate(f"{cint(_fiscal_year_start(day.year, day.month))}-07-01")
	if not filters.get("from_date") or getdate(filters["from_date"]) != fy_from:
		return None
	if not filters.get("to_date") or getdate(filters["to_date"]) != day:
		return None

	staff = (staff or filters.get("staff") or "").strip()
	supervisor = (filters.get("supervisor") or "").strip()
	roster = _get_sme_staff({"supervisor": supervisor} if supervisor and not staff else {})
	if staff:
		needle = staff.lower()
		roster = [
			s
			for s in roster
			if needle in {(s.get(k) or "").strip().lower() for k in ("key", "employee", "employee_name", "user_id")}
		]
	sessions = [
		s
		for s in get_sme_onsite_sessions(
			roster, fy_from, day, province=filters.get("province"), city=filters.get("city")
		)
		if s["participants"]
	]

	count = sum(s["participants"] for s in sessions)
	label = _("Onsite Workshop Participants")
	return {
		"metric": "workshop_registration",
		"label": label,
		"count": count,
		"breakdown": [],
		"subtitle": "",
		"title": _("{0}: {1}").format(label, count),
		"from_date": str(fy_from),
		"to_date": str(day),
		"staff": staff,
		"rows": [
			{
				"name": s["name"],
				"url": s["url"] or "#",
				"visit_date": s["date"],
				"type_label": s["topic"],
				"school": s["school"],
				"officer": s["sme"],
				"participants": s["participants"],
				"remarks": " · ".join(x for x in (s["city"], s["department"]) if x),
			}
			for s in sessions
		],
		"participants": [
			{
				"name": p["name"],
				"contact": p["contact"],
				"school": p["institute"],
				"designation": "",
				"date": s["date"],
				"visit": s["name"],
				"url": s["url"] or "#",
			}
			for s in sessions
			for p in s["attendees"]
		],
	}
