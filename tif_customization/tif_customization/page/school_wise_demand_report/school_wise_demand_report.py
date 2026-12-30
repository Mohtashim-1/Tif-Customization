# Copyright (c) 2026, TIF Customization and contributors
# License: MIT

import json
import re

import frappe
from frappe.utils import flt, getdate

from tif_customization.tif_customization.utils.supply_chain_books import (
	demand_book_catalog,
)
from tif_customization.tif_customization.page.school_wise_book_dispatched.school_wise_book_dispatched import (
	_apply_school_name_filter,
	_school_join_sql,
)


CATEGORIES = {
	"MQH": "mqh_pending", "Qaida": "qaida_pending", "Guide": "guide_pending",
	"KPK Edition": "kpk_pending", "Sindhi": "sindhi_pending", "Other": "other_pending",
}
QUANTITIES = ("total_ordered", "total_delivered", "total_pending", *CATEGORIES.values())


def _category(item):
	"""Give each part exactly one category, even for names like MQH KP or MQH Guide."""
	code = item.item_code.upper()
	text = f"{code} {item.item_name} {item.item_group}".upper()
	if "SINDHI" in text or re.match(r"MQHWB-\d+S", code):
		return "Sindhi"
	if code.startswith("MQKP") or re.search(r"\bKP\b|KPK|KHYBER|PAKHTUN", text):
		return "KPK Edition"
	if "GUIDE" in text or code.startswith("MQHTG") or code == "NQTG":
		return "Guide"
	if "QAIDA" in text or "QUAIDA" in text or code in ("NQ1", "NQW"):
		return "Qaida"
	return "MQH" if "MQH" in text else "Other"


@frappe.whitelist()
def get_report_data(filters=None):
	filters = _parse_filters(filters)
	catalog = {i.item_code: i for i in demand_book_catalog()}
	book_type = filters.get("book_type")
	for item in catalog.values():
		item.category = _category(item)
	if book_type:
		catalog = {k: i for k, i in catalog.items() if i.category == book_type}
	lines = _demand_lines(filters, tuple(catalog)) if catalog else []
	return _group_demand(lines, catalog)


def _new_group(**fields):
	return dict.fromkeys(QUANTITIES, 0.0) | dict(fields, orders=set(), customers=set())


def _group_demand(lines, catalog):
	schools, provinces, cities, parts = {}, {}, {}, {}
	for code, item in catalog.items():
		if not item.disabled:
			parts[code] = _new_group(item_code=code, item_name=item.item_name, category=item.category)

	for line in lines:
		code = line.item_code
		item = catalog[code]
		key = (line.customer, line.province, line.city, line.area)
		if key not in schools:
			schools[key] = _new_group(**{k: line[k] for k in (
				"school", "school_name", "school_status", "school_type", "customer", "city", "province", "area"
			)})
		school = schools[key]
		school["last_order_date"] = max(school.get("last_order_date", ""), str(line.transaction_date))
		if line.delivery_date:
			school["earliest_delivery_date"] = min(school.get("earliest_delivery_date", str(line.delivery_date)), str(line.delivery_date))
		if code not in parts:
			parts[code] = _new_group(item_code=code, item_name=item.item_name, category=item.category)
		province = line.province or frappe._("Unspecified")
		city = line.city or frappe._("Unspecified")
		provinces.setdefault(province, _new_group(province=province))
		cities.setdefault((province, city), _new_group(province=province, city=city))
		for group in (school, parts[code], provinces[province], cities[province, city]):
			group["orders"].add(line.sales_order)
			group["customers"].add(line.customer)
			group["total_ordered"] += flt(line.qty)
			group["total_delivered"] += flt(line.delivered_qty)
			pending = flt(line.qty) - flt(line.delivered_qty)
			group["total_pending"] += pending
			group[CATEGORIES[item.category]] += pending

	def finish(groups):
		for group in groups.values():
			orders = sorted(group.pop("orders"))
			group["sales_orders"] = len(orders)
			group["sales_order_nos"] = ", ".join(orders)
			group["schools"] = len(group.pop("customers"))
		return sorted(groups.values(), key=lambda r: -r["total_pending"])

	summary = {key: sum(r[key] for r in schools.values()) for key in QUANTITIES}
	summary["schools"] = len({r.customer for r in lines})
	summary["sales_orders"] = len({r.sales_order for r in lines})
	return {
		"rows": finish(schools), "summary": summary, "parts": finish(parts),
		"provinces": finish(provinces), "cities": finish(cities),
	}


def _parse_filters(filters):
	if isinstance(filters, str):
		filters = json.loads(filters or "{}")
	return filters or {}


def _demand_lines(filters, codes):
	where = [
		"so.docstatus = 1",
		"so.status NOT IN ('Closed', 'Cancelled', 'Completed')",
		"IFNULL(so.per_delivered, 0) < 100",
		"(IFNULL(soi.qty, 0) - IFNULL(soi.delivered_qty, 0)) > 0",
		"soi.item_code IN %(codes)s",
	]
	params = {"codes": codes}

	if filters.get("from_date"):
		where.append("so.transaction_date >= %(from_date)s")
		params["from_date"] = getdate(filters["from_date"])
	if filters.get("to_date"):
		where.append("so.transaction_date <= %(to_date)s")
		params["to_date"] = getdate(filters["to_date"])

	if filters.get("school") or filters.get("school_name") or filters.get("customer"):
		_apply_school_name_filter(
			where,
			params,
			filters,
			customer_field="so.customer",
			customer_name_field="so.customer_name",
		)

	if filters.get("city"):
		where.append("(COALESCE(NULLIF(TRIM(s.city), ''), TRIM(addr.city), '') = %(city)s)")
		params["city"] = filters["city"]

	if filters.get("province"):
		where.append(
			"(TRIM(COALESCE(NULLIF(TRIM(s.province), ''), TRIM(addr.state), '')) = %(province)s)"
		)
		params["province"] = str(filters["province"]).strip()

	if filters.get("sales_order"):
		where.append("so.name = %(sales_order)s")
		params["sales_order"] = filters["sales_order"]

	if filters.get("area"):
		where.append("(COALESCE(NULLIF(TRIM(s.area), ''), TRIM(addr.custom_area), '') = %(area)s)")
		params["area"] = filters["area"]

	if filters.get("school_status"):
		where.append("s.status = %(school_status)s")
		params["school_status"] = filters["school_status"]

	where_clause = " AND ".join(where)
	rows = frappe.db.sql(
		f"""
		SELECT
			COALESCE(s.name, '') AS school,
			COALESCE(NULLIF(s.school_name, ''), so.customer_name, so.customer) AS school_name,
			so.customer AS customer,
			COALESCE(s.status, '') AS school_status,
			COALESCE(s.school_type, '') AS school_type,
			COALESCE(NULLIF(TRIM(s.city), ''), TRIM(addr.city), '') AS city,
			TRIM(COALESCE(NULLIF(TRIM(s.province), ''), TRIM(addr.state), '')) AS province,
			COALESCE(NULLIF(TRIM(s.area), ''), TRIM(addr.custom_area), '') AS area,
			so.name AS sales_order, so.transaction_date, so.delivery_date,
			soi.item_code, soi.qty, soi.delivered_qty
		FROM `tabSales Order` so
		INNER JOIN `tabSales Order Item` soi ON soi.parent = so.name
		LEFT JOIN `tabAddress` addr ON addr.name = so.customer_address
		{_school_join_sql().replace("dn.", "so.")}
		WHERE {where_clause}
		ORDER BY so.transaction_date DESC, so.name, soi.idx
		""",
		params,
		as_dict=True,
	)
	return rows


PROVINCE_OPTIONS = (
	"Sindh",
	"Punjab",
	"KPK",
	"Balochistan",
	"ICT",
	"AJK",
	"Gilgit Baltistan",
)


@frappe.whitelist()
def get_filter_options():
	"""Province list for filter (always includes KPK + values seen on open demand)."""
	seen = set(
		frappe.db.sql(
			"""
			SELECT DISTINCT TRIM(COALESCE(NULLIF(TRIM(s.province), ''), TRIM(addr.state), '')) AS province
			FROM `tabSales Order` so
			LEFT JOIN `tabAddress` addr ON addr.name = so.customer_address
			LEFT JOIN `tabSchool` s ON (
				s.school_name = so.customer_name
				OR s.name = so.customer
			)
			WHERE so.docstatus = 1
			  AND so.status NOT IN ('Closed', 'Cancelled', 'Completed')
			  AND IFNULL(so.per_delivered, 0) < 100
			  AND TRIM(COALESCE(NULLIF(TRIM(s.province), ''), TRIM(addr.state), '')) != ''
			"""
		)
	)
	provinces = []
	for p in PROVINCE_OPTIONS:
		provinces.append(p)
	for p in sorted(v[0] for v in seen if v and v[0]):
		if p not in provinces:
			provinces.append(p)
	return {"provinces": provinces}
