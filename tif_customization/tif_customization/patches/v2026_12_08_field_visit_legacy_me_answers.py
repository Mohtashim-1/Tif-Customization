import frappe
from frappe.query_builder import Criterion
from frappe.query_builder.functions import Trim

from tif_customization.tif_customization.doctype.field_visit.field_visit import (
	LEGACY_ME_COUNT_FIELDS,
	LEGACY_ME_YES_NO_FIELDS,
	get_legacy_me_answer_updates,
)


def execute():
	visit = frappe.qb.DocType("Field Visit")
	fields = LEGACY_ME_YES_NO_FIELDS + LEGACY_ME_COUNT_FIELDS
	filters = [Trim(visit[fieldname]).isin(("0", "1")) for fieldname in LEGACY_ME_YES_NO_FIELDS]
	filters.extend(Trim(visit[fieldname]) == "0" for fieldname in LEGACY_ME_COUNT_FIELDS)
	rows = (
		frappe.qb.from_(visit)
		.select(visit.name, visit.type, *(visit[fieldname] for fieldname in fields))
		.where(Criterion.any(filters))
		.for_update()
		.run(as_dict=True)
	)
	for row in rows:
		frappe.db.set_value(
			"Field Visit", row.name, get_legacy_me_answer_updates(row), update_modified=False
		)
