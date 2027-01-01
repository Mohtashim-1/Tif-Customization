"""Add the Quran staff quiz level on Employee."""

from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
	create_custom_fields(
		{
			"Employee": [
				{
					"fieldname": "custom_quran_quiz_level",
					"label": "Quran Quiz Level",
					"fieldtype": "Select",
					"options": "\nBeginner\nIntermediate\nAdvance",
					"insert_after": "employment_type",
					"description": "1-Beginner, 2-Intermediate, 3-Advance. Used for the Quran Learning staff quiz.",
				}
			]
		},
		update=True,
	)
