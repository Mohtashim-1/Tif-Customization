# Copyright (c) 2026, TIF and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_first_day, getdate


class IncomeTaxDeposit(Document):
	def validate(self):
		self.payroll_month = getdate(get_first_day(self.payroll_month))
		for field in ("deposit_bank", "branch_city", "cpr_no"):
			self.set(field, (self.get(field) or "").strip())

		if frappe.db.exists(
			"Income Tax Deposit",
			{"company": self.company, "payroll_month": self.payroll_month, "name": ["!=", self.name]},
		):
			frappe.throw(
				_("Deposit details for {0} already exist.").format(self.payroll_month.strftime("%B %Y"))
			)
