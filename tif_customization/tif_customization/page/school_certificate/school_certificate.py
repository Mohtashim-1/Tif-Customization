import base64
import json
import re

import frappe
from frappe import _
from frappe.model.naming import getseries
from frappe.utils import cint, cstr, escape_html, getdate, now_datetime, today
from frappe.utils.response import as_raw

from tif_customization.tif_customization.api.school_dataset import PROVINCE_ALIASES, clean_label, fetch_schools

PAGE_ROLES = ("System Manager", "School Approval", "Field Staff Manager", "SME Manager", "COO", "HOD")

CERT_DOCTYPE = "Mission Partner Certificate"
PDF_SERIES = "Mission Partner Certificate PDF"


def _check_access():
	if frappe.session.user == "Administrator":
		return
	if not set(frappe.get_roles()) & set(PAGE_ROLES):
		frappe.throw(_("Not permitted to issue school certificates."), frappe.PermissionError)


MASTER_PROGRAMS = (("qps", "QPS"), ("tps", "TPS"), ("cee", "CEE"))


def _school_key(name):
	# Same key as field_visit_drilldown._school_key_sql: tabs/newlines -> space, trim, lowercase
	return re.sub(r"[\t\n\r]", " ", cstr(name)).strip().lower()


def _loose_key(name):
	# Spelling-insensitive key, only to avoid listing the same school twice
	return re.sub(r"[^a-z0-9]", "", cstr(name).lower())


def _master_program_schools(skip_keys, schools=None):
	"""Schools whose School master shows QPS, TPS or CEE as Active (program running),
	even when no Field Visit has been logged for them."""
	wanted = {_school_key(s) for s in schools} if schools else None
	out = []
	by_loose = {}
	for s in frappe.get_all(
		"School",
		filters={"docstatus": ("<", 2)},
		or_filters={"qps": "Active", "tps": "Active", "cee": "Active"},
		fields=["school_name", "customer", "province", "city", "complete_school_address", "qps", "tps", "cee"],
		order_by="modified desc",
	):
		label = clean_label(s.school_name)
		key = _school_key(s.school_name)
		loose = _loose_key(label)
		running = [{"label": code, "dept": code} for field, code in MASTER_PROGRAMS if s.get(field) == "Active"]
		if loose in by_loose:
			# Same school entered twice in the master (e.g. "Al-Shams" / "Al Shams"): combine programs
			row = by_loose[loose]
			for p in running:
				if p not in row["running"]:
					row["running"].append(p)
			row["running"].sort(key=lambda p: p["label"])
			row["model"] = "ABC"[max(0, 3 - len(row["running"]))]
			continue
		if not key or loose in skip_keys or (wanted is not None and key not in wanted):
			continue
		skip_keys.add(loose)
		by_loose[loose] = row = (
			{
				"school": key,
				"school_label": label,
				"customer": s.customer or "",
				"first_visit": None,
				"last_visit": None,
				"last_by": "",
				"last_type": "",
				"visits": 0,
				"marketing_visits": 0,
				"followup_visits": 0,
				"me_visits": 0,
				"province": PROVINCE_ALIASES.get(cstr(s.province).strip(), cstr(s.province).strip()),
				"city": cstr(s.city),
				"address": clean_label(s.complete_school_address),
				"running": running,
				"bucket": "Active",
				"model": "ABC"[max(0, 3 - len(running))] if running else "0",
				"eligible": True,
			}
		)
		out.append(row)
	return out


def _fetch_schools(from_date=None, to_date=None, schools=None):
	"""Eligible = any program running: from submitted Field Visits (SME Summary rule)
	or from the School master (QPS / TPS / CEE = Active)."""
	rows = fetch_schools(from_date=from_date, to_date=to_date, schools=schools)
	skip = {_loose_key(r["school_label"]) for r in rows if r["eligible"]}
	return rows + _master_program_schools(skip, schools)


@frappe.whitelist()
def get_schools(search=None, province=None, city=None, from_date=None, to_date=None, eligible_only=1):
	_check_access()
	rows = _fetch_schools(from_date=from_date, to_date=to_date)

	total_eligible = sum(1 for r in rows if r["eligible"])
	search = cstr(search).strip().lower()
	province = cstr(province).strip()
	city = cstr(city).strip().lower()

	def keep(r):
		if cint(eligible_only) and not r["eligible"]:
			return False
		if province and r["province"] != province:
			return False
		if city and city not in r["city"].lower():
			return False
		if search and search not in r["school_label"].lower() and search not in r["school"].lower():
			return False
		return True

	filtered = sorted((r for r in rows if keep(r)), key=lambda r: r["school_label"].lower())
	if filtered:
		numbers = {
			record.school: record.certificate_no
			for record in frappe.get_all(
				CERT_DOCTYPE,
				filters={"school": ("in", [r["school"] for r in filtered])},
				fields=["school", "certificate_no"],
			)
		}
		for row in filtered:
			row["certificate_no"] = numbers.get(row["school"]) or ""
	buckets = {b: sum(1 for r in rows if r["bucket"] == b) for b in ("Active", "Active New", "Model 0")}
	return {
		"rows": filtered,
		"total_schools": len(rows),
		"total_eligible": total_eligible,
		"active": buckets["Active"],
		"active_new": buckets["Active New"],
		"model_0": buckets["Model 0"],
		"provinces": sorted({r["province"] for r in rows if r["province"]}),
	}


def _data_uri(rel_path, mime):
	path = frappe.get_app_path("tif_customization", "public", *rel_path.split("/"))
	with open(path, "rb") as f:
		return f"data:{mime};base64," + base64.b64encode(f.read()).decode()


def _certificate_image_uri():
	return _data_uri("images/mission_partner_certificate.jpg", "image/jpeg")


def _signature_uri():
	return _data_uri("images/director_signature.png", "image/png")


def _font_uri(weight):
	return _data_uri(f"fonts/Poppins-{weight}.ttf", "font/ttf")


def _record_download(row, cert_date):
	# Keep the restarted PDF series separate from the legacy document names.
	# Lock the counter before checking the school so simultaneous first downloads agree.
	frappe.db.sql(
		"INSERT INTO `tabSeries` (`name`, `current`) VALUES (%s, 0) ON DUPLICATE KEY UPDATE `current` = `current`",
		(PDF_SERIES,),
	)
	record = frappe.db.get_value(
		CERT_DOCTYPE,
		{"school": row["school"]},
		["name", "download_count", "certificate_no"],
		as_dict=True,
		for_update=True,
	)
	number = record.certificate_no if record else None
	if not number:
		number = f"TIF-MP{getseries(PDF_SERIES, 5)}"
	timestamp = now_datetime()
	if record:
		updates = {
			"certificate_no": number,
			"last_downloaded_on": timestamp,
			"download_count": cint(record.download_count) + 1,
		}
		if cert_date:
			updates["certificate_date"] = cert_date
		frappe.db.set_value(
			CERT_DOCTYPE,
			record.name,
			updates,
			update_modified=False,
		)
	else:
		frappe.get_doc(
			{
				"doctype": CERT_DOCTYPE,
				"school": row["school"],
				"school_name": row["school_label"],
				"certificate_no": number,
				"certificate_date": cert_date or getdate(today()),
				"issued_by": frappe.session.user,
				"last_downloaded_on": timestamp,
				"download_count": 1,
			}
		).insert(ignore_permissions=True)
	return number


def _name_font_size(name):
	n = len(name)
	if n > 60:
		return 19
	if n > 45:
		return 23
	if n > 32:
		return 28
	return 34


def _certificate_html(name, number):
	img = _certificate_image_uri()
	sig = _signature_uri()
	font_semibold = _font_uri("SemiBold")
	return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
	@font-face {{ font-family: "Poppins"; src: url("{font_semibold}") format("truetype"); font-weight: 600; font-style: normal; }}
	@page {{ size: 297mm 229.4mm; margin: 0; }}
	html, body {{ margin: 0; padding: 0; }}
	.cert {{ position: relative; width: 297mm; height: 229.4mm; overflow: hidden; }}
	.bg {{ position: absolute; left: 0; top: 0; width: 297mm; height: 229.4mm; }}
	.cert-no {{ position: absolute; right: 14mm; top: 15mm; text-align: right; color: #fff;
		font: 600 12pt / 1.35 "Poppins", sans-serif; letter-spacing: .04em; }}
	.cert-no span {{ display: block; font-size: 7pt; letter-spacing: .18em; text-transform: uppercase; }}
	.name-wrap {{ position: absolute; left: 22mm; width: 253mm; top: 122mm; height: 32mm; display: table; }}
	.name {{ display: table-cell; vertical-align: middle; text-align: center;
		font-family: "Poppins", sans-serif; color: #263b5e; font-weight: 600; line-height: 1.2; }}
	.sig {{ position: absolute; left: 126mm; top: 171mm; width: 45mm; height: auto; }}
	/* Cover the baked-in footer text with a matching blank area from the same background. */
	.footer-bg {{ position: absolute; left: 105.86mm; top: 209.10mm; width: 85.28mm; height: 5.81mm;
		background: url("{img}") -81.21mm -215.77mm / 297mm 229.4mm no-repeat; }}
	.website {{ position: absolute; left: 0; top: 208.5mm; width: 297mm; text-align: center;
		font: 600 11pt / 7.5mm "Poppins", sans-serif; color: #263b5e; }}
</style></head><body>
<div class="cert">
	<img class="bg" src="{img}" alt="">
	<div class="cert-no"><span>Certificate No.</span>{escape_html(number)}</div>
	<div class="name-wrap"><div class="name" style="font-size:{_name_font_size(name)}pt">{escape_html(name)}</div></div>
	<img class="sig" src="{sig}" alt="">
	<div class="footer-bg"></div>
	<div class="website">WWW.TIF.EDU.PK</div>
</div>
</body></html>"""


@frappe.whitelist(methods=["POST"])
def download_certificates(schools=None, cert_date=None, from_date=None, to_date=None):
	_check_access()
	if isinstance(schools, str):
		schools = json.loads(schools) if schools.strip().startswith("[") else [schools]
	schools = [cstr(s) for s in (schools or []) if cstr(s).strip()]
	if not schools:
		frappe.throw(_("Select at least one school."))
	if len(schools) != 1:
		frappe.throw(_("Please download one certificate at a time."))

	school = schools[0]
	rows = _fetch_schools(from_date=from_date, to_date=to_date, schools=schools)
	row = next((r for r in rows if r["school"] == school and r["eligible"]), None)
	if row is None:
		frappe.throw(_("This school has no running program and is not eligible: {0}").format(school))

	# WeasyPrint: the server's unpatched wkhtmltopdf ignores custom page size / zero margins
	from weasyprint import HTML

	name = row["school_label"]
	number = _record_download(row, getdate(cert_date) if cert_date else None)
	pdf = HTML(string=_certificate_html(name, number)).write_pdf()

	filename = f"Mission Partner Certificate - {number} - {name}.pdf"
	frappe.local.response.filename = filename.replace("/", "-")
	frappe.local.response.filecontent = pdf
	frappe.local.response.type = "download"
	response = as_raw()
	response.headers["X-Certificate-Number"] = number
	return response
