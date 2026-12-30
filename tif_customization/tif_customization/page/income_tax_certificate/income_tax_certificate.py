"""Income Tax Certificate (Rule 42) built from the monthly salary sheet."""

import json
import os
import re
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import add_months, cint, flt, get_first_day, get_last_day, getdate, nowdate
from jinja2 import Environment

from tif_customization.tif_customization.otr_activity_pay import (
	additional_salary_start,
	apply_project_activity,
	project_activity_for_sheet,
)
from tif_customization.tif_customization.page.variable_components.variable_components_config import (
	VARIABLE_DEDUCTIONS,
	resolve_arrear_2_column,
	resolve_component_names,
)
from tif_customization.tif_customization.page.variable_components.variable_components_roster import (
	get_included_employee_ids,
)
from tif_customization.tif_customization.payroll_utils import get_assignment_base_by_employee

ALLOWED_ROLES = {"System Manager", "HR Manager", "HR User", "Accounts Manager"}

GROSS_BASIC = "Gross Salary + Arrears"
GROSS_BONUS = "Gross Salary + Arrears + Bonus"
GROSS_ALL = "Gross Salary + All Allowances"

DEFAULT_SETTINGS = {
	"company_name": "The ILM Foundation",
	"company_address": "245-1/I, PECHS, Block-6, Karachi.",
	"company_ntn": "3537550-7 & F722743",
	"signatory_name": "",
	"signatory_title": "",
	"tax_section": "149",
	"nature": "Salary",
	"gross_basis": GROSS_BASIC,
	"deposit_date_format": "Month, Year",
	"show_employee_address": 1,
	"show_letterhead": 1,
}
DEPOSIT_FIELDS = ("deposit_date", "deposit_bank", "branch_city", "cpr_no")
OVERRIDE_FIELDS = (
	"serial_no",
	"gross_amount",
	"name_on_certificate",
	"address_on_certificate",
	"period_from",
	"period_to",
	"vide",
)
TAX_COMPONENTS = next(c["components"] for c in VARIABLE_DEDUCTIONS if c["key"] == "tax")


def _check_access():
	if frappe.session.user == "Administrator":
		return
	if not ALLOWED_ROLES & set(frappe.get_roles()):
		frappe.throw(_("You are not permitted to access income tax certificates."), frappe.PermissionError)


def _parse(value, default=None):
	if value in (None, ""):
		return default
	return json.loads(value) if isinstance(value, str) else value


def _rupees(value):
	return int(Decimal(str(flt(value))).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _clean(value):
	value = re.sub(r"\s+", " ", str(value or "")).strip()
	return "" if value.lower() in {"-", "--", "n/a", "na", "nil", "none", "0"} else value


def _month(value):
	return getdate(get_first_day(value))


def _company(company=None):
	return company or frappe.defaults.get_global_default("company") or "The ILM Foundation"


def _settings():
	stored = frappe.db.get_singles_dict("Tax Certificate Settings")
	out = frappe._dict(DEFAULT_SETTINGS)
	if stored:
		for key in DEFAULT_SETTINGS:
			if key in stored:
				out[key] = stored[key] if stored[key] is not None else ""
		for key in ("company_name", "tax_section", "nature", "gross_basis", "deposit_date_format"):
			out[key] = out[key] or DEFAULT_SETTINGS[key]
	out.show_employee_address = cint(out.show_employee_address)
	out.show_letterhead = cint(out.show_letterhead)
	return out


def _fiscal_year(fiscal_year):
	fy = frappe.db.get_value(
		"Fiscal Year", fiscal_year, ["name", "year_start_date", "year_end_date"], as_dict=True
	)
	if not fy:
		frappe.throw(_("Select a valid Fiscal Year."))
	fy.start, fy.end = getdate(fy.year_start_date), getdate(fy.year_end_date)
	fy.months = []
	month = _month(fy.start)
	while month <= fy.end:
		fy.months.append(month)
		month = getdate(add_months(month, 1))
	return fy


# ---------------------------------------------------------------- payroll data


def _gross_for(basis, base, amounts, earning_keys):
	gross = flt(base) + flt(amounts.get("arrear_2")) + flt(amounts.get("arrear"))
	if basis == GROSS_BONUS:
		gross += flt(amounts.get("bonus"))
	elif basis == GROSS_ALL:
		gross += sum(flt(amounts.get(k)) for k in earning_keys if k not in ("arrear", "reimbursement"))
	return gross


def _payroll_data(company, fy, basis, employees=None):
	"""Return {employee: {month: {"gross", "tax", "source"}}} and the set of months with payroll."""
	from tif_customization.tif_customization.page.variable_components.variable_components import (
		_compute_variable_row_totals,
		_per_working_days_employees,
		_salary_reference_by_employee,
	)

	earnings, _deductions = resolve_component_names()
	earning_keys = [c["key"] for c in earnings]
	comp_to_key = {c["component"]: c["key"] for c in earnings}
	arrear_2 = resolve_arrear_2_column()
	if arrear_2:
		comp_to_key[arrear_2["component"]] = "arrear_2"
	for comp in TAX_COMPONENTS:
		comp_to_key[comp] = "tax"

	runs = frappe.db.sql(
		"""
		select start_date, end_date from `tabVariable Components Payment`
		where company=%s and end_date between %s and %s
		group by start_date, end_date
		having sum(payable_amount > 0) * 2 >= count(*)
		order by end_date, start_date
		""",
		(company, fy.start, fy.end),
		as_dict=True,
	)

	data = defaultdict(dict)
	covered = set()
	wanted = set(employees) if employees else None

	def add(emp, month, gross, tax, source):
		row = data[emp].setdefault(month, {"gross": 0.0, "tax": 0.0, "source": source})
		row["gross"] += gross
		row["tax"] += tax

	for run in runs:
		start, end = getdate(run.start_date), getdate(run.end_date)
		month = _month(end)
		covered.add(month)

		payments = {
			p.employee: flt(p.payable_amount)
			for p in frappe.get_all(
				"Variable Components Payment",
				filters={"company": company, "start_date": start, "end_date": end},
				fields=["employee", "payable_amount"],
			)
		}
		ads = defaultdict(dict)
		for row in frappe.get_all(
			"Additional Salary",
			filters={
				"company": company,
				"salary_component": ["in", list(comp_to_key)],
				"payroll_date": ["between", [additional_salary_start(company, start, end), end]],
				"docstatus": 1,
				"disabled": 0,
			},
			fields=["employee", "salary_component", "amount"],
			order_by="modified asc",
		):
			ads[row.employee][comp_to_key[row.salary_component]] = flt(row.amount)

		members = {e for e, amt in payments.items() if amt > 0}
		unpaid_taxed = {e for e, a in ads.items() if e not in payments and _rupees(a.get("tax")) > 0}
		if unpaid_taxed:
			members |= unpaid_taxed & set(get_included_employee_ids(company, start, end))
		# One salary per employee per month, even if overlapping runs exist.
		members = {e for e in members if month not in data.get(e, {})}
		if wanted is not None:
			members &= wanted
		if not members:
			continue

		emp_rows = frappe.get_all(
			"Employee",
			filters={"name": ["in", list(members)], "company": company},
			fields=["name", "employee_name", "department", "employment_type", "company", "status"],
		)
		ids = [e.name for e in emp_rows]
		if not ids:
			continue
		base = get_assignment_base_by_employee(ids, end, company)
		missing = [e for e in ids if not base.get(e)]
		if missing:
			for slip in frappe.get_all(
				"Salary Slip",
				filters={"employee": ["in", missing], "start_date": start, "end_date": end, "docstatus": ["<", 2]},
				fields=["employee", "gross_pay"],
			):
				base[slip.employee] = flt(slip.gross_pay)
		per_day = _per_working_days_employees(ids, end)
		if per_day:
			refs = _salary_reference_by_employee([e for e in emp_rows if e.name in per_day], start, end, company)
			for e, ref in refs.items():
				base[e] = _compute_variable_row_totals(ref, {}, [], [])["base_gross"]
		activity = project_activity_for_sheet(company, start, end, emp_rows)

		for e in ids:
			amounts = dict(ads.get(e, {}))
			gross_base = flt(base.get(e))
			if activity.get(e) is not None:
				_salary, amounts = apply_project_activity({}, amounts, earning_keys, activity[e])
				gross_base = flt(activity[e]["gross"])
			add(e, month, _gross_for(basis, gross_base, amounts, earning_keys), flt(amounts.get("tax")), "Payroll")

	# Months with no saved salary sheet fall back to submitted salary slips.
	slips = [
		s
		for s in frappe.get_all(
			"Salary Slip",
			filters={"company": company, "docstatus": 1, "end_date": ["between", [fy.start, fy.end]]},
			fields=["name", "employee", "end_date", "gross_pay"],
		)
		if _month(s.end_date) not in covered
	]
	if slips:
		covered |= {_month(s.end_date) for s in slips}
		if wanted is not None:
			slips = [s for s in slips if s.employee in wanted]
		details = defaultdict(dict)
		if slips:
			for d in frappe.get_all(
				"Salary Detail",
				filters={"parent": ["in", [s.name for s in slips]], "parenttype": "Salary Slip",
					"salary_component": ["in", list(comp_to_key)]},
				fields=["parent", "salary_component", "amount"],
			):
				key = comp_to_key[d.salary_component]
				details[d.parent][key] = details[d.parent].get(key, 0) + flt(d.amount)
		for s in slips:
			amounts = details.get(s.name, {})
			base = flt(s.gross_pay) - sum(flt(amounts.get(k)) for k in [*earning_keys, "arrear_2"])
			add(s.employee, _month(s.end_date), _gross_for(basis, base, amounts, earning_keys),
				flt(amounts.get("tax")), "Salary Slip")

	return data, covered


def _deposits(company, fy):
	return {
		_month(d.payroll_month): d
		for d in frappe.get_all(
			"Income Tax Deposit",
			filters={"company": company, "payroll_month": ["between", [fy.months[0], fy.end]]},
			fields=["name", "payroll_month", *DEPOSIT_FIELDS],
		)
	}


def _records(fy, employees=None):
	filters = {"fiscal_year": fy.name}
	if employees:
		filters["employee"] = ["in", list(employees)]
	records = frappe.get_all(
		"Employee Tax Certificate", filters=filters, fields=["name", "employee", *OVERRIDE_FIELDS]
	)
	by_name = {r.name: r for r in records}
	for r in records:
		r.entries = []
	if by_name:
		for row in frappe.get_all(
			"Employee Tax Certificate Entry",
			filters={"parent": ["in", list(by_name)], "parenttype": "Employee Tax Certificate"},
			fields=["parent", "payroll_month", "gross_amount", "tax_amount", *DEPOSIT_FIELDS],
			order_by="payroll_month asc, idx asc",
		):
			by_name[row.parent].entries.append(row)
	return {r.employee: r for r in records}


def _deposit_values(own, shared):
	out = {}
	for f in DEPOSIT_FIELDS:
		value = (own or {}).get(f) or (shared or {}).get(f) or ""
		out[f] = str(value) if value else ""
	return out


def _build(company, fy, employees=None, include_untaxed=False):
	settings = _settings()
	payroll, covered = _payroll_data(company, fy, settings.gross_basis, employees)
	records = _records(fy, employees)
	deposits = _deposits(company, fy)

	ids = set(employees) if employees else set(payroll) | set(records)
	if not ids:
		return settings, [], covered, deposits

	meta = frappe.get_meta("Employee")
	fields = ["name", "employee_name", "department", "designation", "status", "current_address", "permanent_address"]
	fields += [f for f in ("employee_code_old", "cnic", "ntn_no_") if meta.has_field(f)]
	rows = []
	for emp in frappe.get_all(
		"Employee", filters={"name": ["in", list(ids)], "company": company}, fields=fields,
		order_by="employee_name asc",
	):
		rec = records.get(emp.name) or frappe._dict(entries=[])
		pay = payroll.get(emp.name, {})
		manual = defaultdict(list)
		for entry in rec.entries:
			manual[_month(entry.payroll_month)].append(entry)

		months = []
		for month in fy.months:
			shared = deposits.get(month)
			base = {"month": str(month), "month_label": month.strftime("%B %Y")}
			if month in manual:
				for entry in manual[month]:
					own = {f: (str(entry.get(f)) if entry.get(f) else "") for f in DEPOSIT_FIELDS}
					tax = _rupees(entry.tax_amount)
					months.append({
						**base, "source": "Manual", "gross": _rupees(entry.gross_amount), "tax": tax,
						"show": bool(tax or own["cpr_no"]), "own": own, **_deposit_values(entry, shared),
					})
			elif month in pay:
				tax = _rupees(pay[month]["tax"])
				months.append({
					**base, "source": pay[month]["source"], "gross": _rupees(pay[month]["gross"]), "tax": tax,
					"show": bool(tax), "own": {}, **_deposit_values(None, shared),
				})

		total_tax = sum(m["tax"] for m in months)
		if not (total_tax or include_untaxed or employees or rec.get("name")):
			continue
		computed_gross = sum(m["gross"] for m in months)
		name = _clean(emp.employee_name)
		address = _clean(emp.current_address) or _clean(emp.permanent_address)
		rows.append({
			"employee": emp.name,
			"employee_code": _clean(emp.get("employee_code_old")) or emp.name,
			"employee_name": name,
			"name_on_certificate": _clean(rec.name_on_certificate) or name,
			"address": _clean(rec.address_on_certificate) or (address if settings.show_employee_address else ""),
			"department": emp.department or "",
			"designation": emp.designation or "",
			"status": emp.status,
			"cnic": _clean(emp.get("cnic")),
			"ntn": _clean(emp.get("ntn_no_")),
			"serial_no": rec.serial_no or "",
			"vide": rec.vide or "",
			"period_from": str(rec.period_from or fy.start),
			"period_to": str(rec.period_to or fy.end),
			"computed_gross": computed_gross,
			"gross": _rupees(rec.gross_amount) or computed_gross,
			"gross_overridden": bool(_rupees(rec.gross_amount)),
			"tax": total_tax,
			"tax_months": len({m["month"] for m in months if m["tax"]}),
			"missing_cpr": sum(1 for m in months if m["tax"] and not m["cpr_no"]),
			"has_manual": bool(rec.entries),
			"record": rec.get("name"),
			"overrides": {f: (str(rec.get(f)) if rec.get(f) else "") for f in OVERRIDE_FIELDS},
			"months": months,
		})
	return settings, rows, covered, deposits


# ---------------------------------------------------------------- API


@frappe.whitelist()
def get_defaults():
	_check_access()
	company = _company()
	years = frappe.get_all(
		"Fiscal Year", filters={"disabled": 0}, fields=["name", "year_start_date", "year_end_date"],
		order_by="year_start_date desc",
	)
	latest = frappe.db.sql(
		"""select max(payroll_date) from `tabAdditional Salary`
		where company=%s and docstatus=1 and salary_component in %s and payroll_date <= %s""",
		(company, TAX_COMPONENTS, get_last_day(nowdate())),
	)[0][0]
	ref = getdate(latest or nowdate())
	default = next((y.name for y in years if getdate(y.year_start_date) <= ref <= getdate(y.year_end_date)), None)
	code = "employee_code_old" if frappe.get_meta("Employee").has_field("employee_code_old") else "name"
	staff = frappe.get_all(
		"Employee", filters={"company": company}, fields=["name", "employee_name", "status", f"{code} as code"],
		order_by="status asc, employee_name asc",
	)
	return {
		"company": company,
		"employees": [
			{
				"value": e.name,
				"label": f"{_clean(e.employee_name)} ({e.code or e.name})"
				+ ("" if e.status == "Active" else f" - {e.status}"),
			}
			for e in staff
		],
		"fiscal_years": [y.name for y in years],
		"fiscal_year": default or (years[0].name if years else ""),
	}


@frappe.whitelist()
def get_report(fiscal_year, company=None, include_untaxed=0):
	_check_access()
	company = _company(company)
	fy = _fiscal_year(fiscal_year)
	settings, rows, covered, deposits = _build(company, fy, include_untaxed=cint(include_untaxed))
	this_month = _month(nowdate())
	tax_by_month = defaultdict(int)
	for r in rows:
		for m in r["months"]:
			tax_by_month[m["month"]] += m["tax"]
	return {
		"settings": settings,
		"rows": rows,
		"missing_months": [m.strftime("%b %Y") for m in fy.months if m not in covered and m < this_month],
		"deposits": [
			{
				"month": str(m),
				"month_label": m.strftime("%B %Y"),
				"tax": tax_by_month[str(m)],
				"has_payroll": m in covered,
				**_deposit_values(None, deposits.get(m)),
			}
			for m in fy.months
		],
	}


@frappe.whitelist()
def get_employee(fiscal_year, employee, company=None):
	_check_access()
	fy = _fiscal_year(fiscal_year)
	_settings_, rows, _covered, _deposits_ = _build(_company(company), fy, [employee])
	if not rows:
		frappe.throw(_("Employee {0} was not found in this company.").format(employee))
	return rows[0]


@frappe.whitelist(methods=["POST"])
def save_deposits(fiscal_year, deposits, company=None):
	_check_access()
	company = _company(company)
	fy = _fiscal_year(fiscal_year)
	existing = _deposits(company, fy)
	for item in _parse(deposits, []):
		month = _month(item.get("month"))
		if month not in fy.months:
			frappe.throw(_("{0} is outside fiscal year {1}.").format(month, fy.name))
		values = {f: (item.get(f) or "").strip() or None for f in DEPOSIT_FIELDS}
		current = existing.get(month)
		if not any(values.values()):
			if current:
				frappe.delete_doc("Income Tax Deposit", current.name)
			continue
		doc = (
			frappe.get_doc("Income Tax Deposit", current.name)
			if current
			else frappe.new_doc("Income Tax Deposit", company=company, payroll_month=month)
		)
		doc.update(values)
		doc.save()
	return True


@frappe.whitelist(methods=["POST"])
def save_employee(fiscal_year, employee, values):
	_check_access()
	values = _parse(values, {})
	name = frappe.db.exists("Employee Tax Certificate", {"employee": employee, "fiscal_year": fiscal_year})
	doc = (
		frappe.get_doc("Employee Tax Certificate", name)
		if name
		else frappe.new_doc("Employee Tax Certificate", employee=employee, fiscal_year=fiscal_year)
	)
	for f in OVERRIDE_FIELDS:
		doc.set(f, flt(values.get(f)) if f == "gross_amount" else ((values.get(f) or "").strip() or None))
	doc.set("entries", [])
	for entry in values.get("entries") or []:
		doc.append("entries", {
			"payroll_month": entry.get("month"),
			"gross_amount": flt(entry.get("gross")),
			"tax_amount": flt(entry.get("tax")),
			**{f: (entry.get(f) or "").strip() or None for f in DEPOSIT_FIELDS},
		})
	if not doc.entries and not any(doc.get(f) for f in OVERRIDE_FIELDS):
		if name:
			frappe.delete_doc("Employee Tax Certificate", name)
		return None
	doc.save()
	return doc.name


@frappe.whitelist(methods=["POST"])
def save_settings(values):
	_check_access()
	values = _parse(values, {})
	doc = frappe.get_single("Tax Certificate Settings")
	for key in DEFAULT_SETTINGS:
		if key in values:
			doc.set(key, values[key])
	doc.save()
	return _settings()


@frappe.whitelist()
def download_excel(fiscal_year, company=None, include_untaxed=0):
	from frappe.utils.xlsxutils import make_xlsx

	_check_access()
	fy = _fiscal_year(fiscal_year)
	_s, rows, _c, _d = _build(_company(company), fy, include_untaxed=cint(include_untaxed))
	header = ["S. No.", "Employee Code", "Employee", "Department", "CNIC", "NTN", "Gross Amount"]
	header += [m.strftime("%b %Y") for m in fy.months] + ["Total Tax"]
	sheet = [header]
	totals = [0] * (len(fy.months) + 2)
	for r in rows:
		by_month = defaultdict(int)
		for m in r["months"]:
			by_month[m["month"]] += m["tax"]
		nums = [r["gross"], *[by_month[str(m)] for m in fy.months], r["tax"]]
		totals = [a + b for a, b in zip(totals, nums)]
		sheet.append([_safe(v) for v in (r["serial_no"], r["employee_code"], r["name_on_certificate"],
			r["department"], r["cnic"], r["ntn"])] + nums)
	sheet.append(["", "", "Total", "", "", ""] + totals)
	frappe.response["filename"] = f"Income Tax Certificate {fy.name}.xlsx"
	frappe.response["filecontent"] = make_xlsx(
		sheet, "Income Tax", column_widths=[10, 14, 32, 30, 18, 14] + [14] * len(totals)
	).getvalue()
	frappe.response["type"] = "binary"


def _safe(value):
	value = str(value or "")
	return "'" + value if value[:1] in ("=", "+", "-", "@") else value


# ---------------------------------------------------------------- certificate


def _words(n):
	from num2words import num2words

	text = num2words(int(n), lang="en").replace(",", "").replace("-", " ")
	return " ".join(w if w == "and" else w.capitalize() for w in text.split()) + " Only"


def _fmt(n):
	return f"{int(n):,}"


def _certificate(row, settings, issue_date, duplicate):
	def deposit_date(value):
		if not value:
			return ""
		d = getdate(value)
		return d.strftime("%d-%m-%Y" if settings.deposit_date_format == "Full Date" else "%B, %Y")

	lines = [
		{**m, "date": deposit_date(m["deposit_date"]), "amount": _fmt(m["tax"]) if m["tax"] else ""}
		for m in row["months"] if m["show"]
	]
	count = len(lines)
	return {
		**row,
		"lines": lines,
		"blank_lines": max(0, 8 - count),
		"density": "dense" if count > 12 else ("compact" if count > 9 else ""),
		"long_address": len(row["address"]) > 85,
		"tax_fmt": _fmt(row["tax"]),
		"gross_fmt": _fmt(row["gross"]),
		"words": _words(row["tax"]),
		"from_fmt": getdate(row["period_from"]).strftime("%d %B %Y"),
		"to_fmt": getdate(row["period_to"]).strftime("%d %B %Y"),
		"issue_fmt": issue_date.strftime("%d %B %Y"),
		"issue_dash": issue_date.strftime("%d-%B-%Y"),
		"duplicate": duplicate,
	}


@frappe.whitelist()
def get_certificate_html(fiscal_year, employees, company=None, issue_date=None, copy_type="Original"):
	_check_access()
	employees = _parse(employees, [])
	if isinstance(employees, str):
		employees = [employees]
	if not employees:
		frappe.throw(_("Select at least one employee."))
	fy = _fiscal_year(fiscal_year)
	settings, rows, _c, _d = _build(_company(company), fy, employees)
	if not rows:
		frappe.throw(_("No employee found."))
	issue = getdate(issue_date or nowdate())
	certs = [_certificate(r, settings, issue, copy_type == "Duplicate") for r in rows]
	with open(os.path.join(os.path.dirname(__file__), "certificate.jinja"), encoding="utf-8") as f:
		template = Environment(autoescape=True).from_string(f.read())
	title = f"Income Tax Certificate {fy.name}"
	if len(certs) == 1:
		title += f" - {certs[0]['name_on_certificate']}"
	return template.render(certs=certs, s=settings, title=title)
