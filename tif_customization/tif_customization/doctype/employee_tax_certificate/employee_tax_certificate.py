# Copyright (c) 2026, TIF and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, get_first_day, getdate


class EmployeeTaxCertificate(Document):
	def validate(self):
		if frappe.db.exists(
			"Employee Tax Certificate",
			{"employee": self.employee, "fiscal_year": self.fiscal_year, "name": ["!=", self.name]},
		):
			frappe.throw(
				_("A tax certificate record for {0} in {1} already exists.").format(
					self.employee, self.fiscal_year
				)
			)

		start, end = (
			getdate(d)
			for d in frappe.db.get_value("Fiscal Year", self.fiscal_year, ["year_start_date", "year_end_date"])
		)
		period_from = getdate(self.period_from) if self.period_from else start
		period_to = getdate(self.period_to) if self.period_to else end
		if period_from > period_to:
			frappe.throw(_("Period From cannot be after Period To."))

		for row in self.entries:
			row.payroll_month = getdate(get_first_day(row.payroll_month))
			if not (getdate(get_first_day(start)) <= row.payroll_month <= end):
				frappe.throw(
					_("Row {0}: {1} is outside fiscal year {2}.").format(
						row.idx, row.payroll_month.strftime("%B %Y"), self.fiscal_year
					)
				)
			if flt(row.tax_amount) < 0 or flt(row.gross_amount) < 0:
				frappe.throw(_("Row {0}: amounts cannot be negative.").format(row.idx))

		self.entries.sort(key=lambda row: row.payroll_month)
		for idx, row in enumerate(self.entries, start=1):
			row.idx = idx
