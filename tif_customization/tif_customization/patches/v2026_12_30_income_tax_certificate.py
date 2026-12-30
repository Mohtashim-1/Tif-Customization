"""Add the Income Tax Certificate page to the HR card of the Reports workspace."""

import frappe

PAGE = "income-tax-certificate"


def execute():
	if not frappe.db.exists("Page", PAGE):
		frappe.reload_doc("tif_customization", "page", "income_tax_certificate", force=True)
	if not frappe.db.exists("Workspace", "Reports"):
		return

	ws = frappe.get_doc("Workspace", "Reports")
	if any(row.link_to == PAGE for row in ws.links):
		return

	links = list(ws.links)
	card = next((i for i, row in enumerate(links) if row.type == "Card Break" and row.label == "HR"), None)
	if card is None:
		return
	pos = card + 1
	while pos < len(links) and links[pos].type != "Card Break":
		pos += 1

	new = ws.append(
		"links",
		{
			"type": "Link",
			"label": "Income Tax Certificate",
			"link_type": "Page",
			"link_to": PAGE,
			"is_query_report": 0,
			"hidden": 0,
			"onboard": 0,
		},
	)
	links.insert(pos, new)
	for idx, row in enumerate(links, start=1):
		row.idx = idx
		if row is new:
			row.db_insert()
		elif idx > pos + 1:
			row.db_update()
	links[card].db_set("link_count", pos - card, update_modified=False)
	frappe.clear_cache(doctype="Workspace")
