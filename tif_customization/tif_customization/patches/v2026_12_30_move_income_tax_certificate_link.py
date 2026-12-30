"""Remove the Income Tax Certificate link from the HR card of the Reports workspace
and point the existing Accounts link to that page."""

import frappe

PAGE = "income-tax-certificate"
ACCOUNTS_LABEL = "Employee Yearly Tax Certificate (UAT)"


def execute():
	if not frappe.db.exists("Page", PAGE):
		frappe.reload_doc("tif_customization", "page", "income_tax_certificate", force=True)
	if not frappe.db.exists("Workspace", "Reports"):
		return

	ws = frappe.get_doc("Workspace", "Reports")
	card = None
	hr_card = None
	kept = []
	removed = False
	for row in ws.links:
		if row.type == "Card Break":
			card = row.label
			if card == "HR":
				hr_card = row
		elif card == "HR" and row.link_to == PAGE:
			frappe.db.delete("Workspace Link", {"name": row.name})
			removed = True
			continue
		elif card == "Accounts" and (row.label or "").strip() == ACCOUNTS_LABEL:
			row.db_set(
				{"link_type": "Page", "link_to": PAGE, "is_query_report": 0}, update_modified=False
			)
		kept.append(row)

	if removed:
		for idx, row in enumerate(kept, start=1):
			if row.idx != idx:
				row.db_set("idx", idx, update_modified=False)
		start = kept.index(hr_card) + 1
		count = 0
		while start + count < len(kept) and kept[start + count].type != "Card Break":
			count += 1
		hr_card.db_set("link_count", count, update_modified=False)

	frappe.clear_cache(doctype="Workspace")
