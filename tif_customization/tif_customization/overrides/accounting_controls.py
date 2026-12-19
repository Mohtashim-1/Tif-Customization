# Copyright (c) 2026, TIF and contributors
# For license information, please see license.txt

"""Accounting & voucher controls for The ILM Foundation:

1. JV Restrictions for Payments — block using Journal Entry to make payments from Bank/Cash.
2. Mandatory JV Approval — require CFO/COO workflow approval before submission & downstream use.
3. One Voucher Against One Cheque — prevent duplicate cheque numbers on Payment Entries.
4. Voucher Print Comma Formatting — comma separators on Payment Entry, Journal Entry, and Donation prints.
5. Financial Reports on Forms Dashboard — GL, Trial Balance, Balance Sheet, P&L under Forms -> Accounts.
6. Endowment Fund Classification — record under Endowment Fund - TIF (never Donation).
7. Rental Income Classification — record under RENT INCOME - TIF (Other Income) & print "Other Income".
"""

from __future__ import annotations

import json
from pathlib import Path

import frappe
from frappe import _
from frappe.utils import flt

AUTHORIZED_JV_APPROVER_ROLES = frozenset({"CFO", "COO"})
BANK_CASH_PARENT_NAMES = frozenset({"Bank Accounts - TIF", "Cash In Hand - TIF"})
ENDOWMENT_ACCOUNT = "Endowment Fund - TIF"
RENTAL_INCOME_ACCOUNT = "RENT INCOME - TIF"
DONATION_GROUP_ACCOUNT = "DONATION - TIF"


def is_bank_or_cash_account(account: str | None) -> bool:
	if not account:
		return False
	info = frappe.db.get_value(
		"Account",
		account,
		["account_type", "parent_account"],
		as_dict=True,
	)
	if not info:
		return False
	if (info.account_type or "") in ("Bank", "Cash"):
		return True
	if (info.parent_account or "") in BANK_CASH_PARENT_NAMES:
		return True
	return False


def _is_bank_account(account: str | None) -> bool:
	if not account:
		return False
	info = frappe.db.get_value(
		"Account",
		account,
		["account_type", "parent_account"],
		as_dict=True,
	)
	if not info:
		return False
	return (info.account_type or "") == "Bank" or (info.parent_account or "") == "Bank Accounts - TIF"


def _is_donation_income_account(account: str | None) -> bool:
	if not account:
		return False
	parent = frappe.db.get_value("Account", account, "parent_account") or ""
	return parent == DONATION_GROUP_ACCOUNT or "DONATION" in account.upper()


def _is_approved_bank_deposit_jv(doc) -> bool:
	"""Allow Cash -> Bank contra deposit JVs created by an approved Bank Deposit."""
	bd_name = doc.get("bank_deposit")
	if not bd_name or not frappe.db.exists("DocType", "Bank Deposit"):
		return False
	bd = frappe.db.get_value("Bank Deposit", bd_name, ["status", "docstatus"], as_dict=True)
	if not bd:
		return False
	if bd.status not in ("Approved", "Submitted") and bd.docstatus != 1:
		return False

	rows = [r for r in (doc.get("accounts") or []) if r.get("account")]
	if not rows:
		return False
	debit_rows = [
		r for r in rows if flt(r.get("debit_in_account_currency")) > 0 or flt(r.get("debit")) > 0
	]
	credit_rows = [
		r for r in rows if flt(r.get("credit_in_account_currency")) > 0 or flt(r.get("credit")) > 0
	]
	return bool(
		debit_rows
		and credit_rows
		and all(is_bank_or_cash_account(r.account) for r in debit_rows + credit_rows)
	)


def validate_journal_entry(doc, method=None):
	"""Enforce:
	1) Journal Vouchers cannot be used for making payments (crediting Bank/Cash).
	2) Default initial workflow state to Draft so every JV enters the approval flow.
	3) Prevent misclassifying Endowment Fund or Rental Income credits into Donation accounts.
	"""
	if doc.is_new() and doc.docstatus == 0 and not doc.get("bank_deposit"):
		if not doc.get("workflow_state") or doc.get("workflow_state") == "Approved":
			doc.workflow_state = "Draft"

	if _is_approved_bank_deposit_jv(doc):
		return

	if (doc.get("voucher_type") or "") in ("Cash Entry", "Bank Entry"):
		frappe.throw(
			_(
				"Journal Vouchers with Voucher Type {0} cannot be used for payments. "
				"Please record payments through Payment Entry."
			).format(frappe.bold(doc.voucher_type)),
			title=_("JV Payment Restriction"),
		)

	credited_bank_cash = []
	remark_text = f"{doc.get('user_remark') or ''} {doc.get('remark') or ''}".lower()
	for row in doc.get("accounts") or []:
		credit_amt = max(flt(row.get("credit_in_account_currency")), flt(row.get("credit")))
		acc = row.get("account")
		if credit_amt > 0 and is_bank_or_cash_account(acc):
			credited_bank_cash.append(acc)
		if credit_amt > 0 and _is_donation_income_account(acc):
			row_rem = f"{remark_text} {(row.get('user_remark') or '').lower()}"
			if "endowment" in row_rem:
				frappe.throw(
					_(
						"Endowment Fund amounts must be recorded under {0}, not under Donation account {1}."
					).format(frappe.bold(ENDOWMENT_ACCOUNT), frappe.bold(acc)),
					title=_("Endowment Fund Classification"),
				)
			if "rental income" in row_rem or "rent income" in row_rem:
				frappe.throw(
					_(
						"Rental Income must be recorded under {0} (Other Income), not under Donation account {1}."
					).format(frappe.bold(RENTAL_INCOME_ACCOUNT), frappe.bold(acc)),
					title=_("Rental Income Classification"),
				)

	if credited_bank_cash:
		accounts_str = ", ".join(sorted(set(credited_bank_cash)))
		frappe.throw(
			_(
				"Journal Vouchers cannot be used for making payments ({0} credited). "
				"Payments must be recorded through Payment Entry."
			).format(frappe.bold(accounts_str)),
			title=_("JV Payment Restriction"),
		)


def before_submit_journal_entry(doc, method=None):
	"""Enforce mandatory JV approval by authorized person (CFO / COO) before submission."""
	validate_journal_entry(doc)

	if _is_approved_bank_deposit_jv(doc):
		if frappe.get_meta("Journal Entry").has_field("workflow_state"):
			doc.workflow_state = "Approved"
		return

	state = (doc.get("workflow_state") or "").strip()
	prev_state = None
	if getattr(doc, "_doc_before_save", None):
		prev_state = (doc._doc_before_save.get("workflow_state") or "").strip()
	elif doc.name and frappe.db.exists("Journal Entry", doc.name):
		prev_state = (frappe.db.get_value("Journal Entry", doc.name, "workflow_state") or "").strip()

	if state != "Approved" or prev_state != "For Approval":
		frappe.throw(
			_(
				"Journal Voucher {0} must go through the approval process (Draft → For Approval → Approved) "
				"before it can be submitted or processed."
			).format(frappe.bold(doc.name or _("New"))),
			title=_("Mandatory JV Approval"),
		)

	user = frappe.session.user
	user_roles = set(frappe.get_roles(user))
	if user != "Administrator" and not (user_roles & AUTHORIZED_JV_APPROVER_ROLES):
		frappe.throw(
			_(
				"Only an authorized approver (CFO / COO) can approve and submit Journal Voucher {0}."
			).format(frappe.bold(doc.name)),
			frappe.PermissionError,
			title=_("Mandatory JV Approval"),
		)

	if user != "Administrator" and doc.owner == user and not (user_roles & AUTHORIZED_JV_APPROVER_ROLES):
		frappe.throw(
			_("Self-approval of Journal Vouchers is not permitted."),
			frappe.PermissionError,
			title=_("Mandatory JV Approval"),
		)


def validate_payment_entry(doc, method=None):
	"""Enforce:
	1) One Payment Voucher against One Cheque (no duplicate cheque / reference numbers).
	2) Block referencing unapproved Journal Entries in Payment Entry references.
	3) Safeguard Endowment Fund & Rental Income receipt accounts against Donation misclassification.
	"""
	if doc.get("reference_no"):
		doc.reference_no = doc.reference_no.strip()

	_validate_no_unapproved_jv_references(doc)
	_validate_one_voucher_per_cheque(doc)
	_validate_receive_account_classification(doc)


def before_submit_payment_entry(doc, method=None):
	validate_payment_entry(doc)


def _validate_no_unapproved_jv_references(doc):
	for ref in doc.get("references") or []:
		if ref.get("reference_doctype") == "Journal Entry" and ref.get("reference_name"):
			je_info = frappe.db.get_value(
				"Journal Entry",
				ref.reference_name,
				["docstatus", "workflow_state"],
				as_dict=True,
			)
			if not je_info or je_info.docstatus != 1 or (
				je_info.get("workflow_state") and je_info.workflow_state != "Approved"
			):
				frappe.throw(
					_(
						"Journal Voucher {0} has not been approved yet. Further processing is restricted until it is approved."
					).format(frappe.bold(ref.reference_name)),
					title=_("Unapproved Journal Voucher"),
				)


def _validate_one_voucher_per_cheque(doc):
	payment_type = (doc.get("payment_type") or "").strip()
	if payment_type not in ("Pay", "Internal Transfer"):
		return

	mode = (doc.get("mode_of_payment") or "").strip()
	is_cheque_mode = "cheque" in mode.lower()
	is_bank_pay = _is_bank_account(doc.get("paid_from"))

	ref_no = (doc.get("reference_no") or "").strip()
	if is_cheque_mode and not ref_no:
		frappe.throw(
			_("Cheque / Reference No is required when Mode of Payment is {0}.").format(
				frappe.bold(mode)
			),
			title=_("Cheque Number Required"),
		)

	if not ref_no or not (is_cheque_mode or is_bank_pay):
		return

	existing = frappe.db.sql(
		"""
		SELECT name, mode_of_payment, paid_from, docstatus
		FROM `tabPayment Entry`
		WHERE docstatus < 2
		  AND payment_type IN ('Pay', 'Internal Transfer')
		  AND name != %(name)s
		  AND LOWER(TRIM(IFNULL(reference_no, ''))) = LOWER(%(ref_no)s)
		  AND (
			%(is_cheque)s = 1
			OR LOWER(IFNULL(mode_of_payment, '')) LIKE '%%cheque%%'
			OR paid_from = %(paid_from)s
		  )
		ORDER BY docstatus DESC, creation ASC
		LIMIT 1
		""",
		{
			"name": doc.name or "",
			"ref_no": ref_no,
			"is_cheque": 1 if is_cheque_mode else 0,
			"paid_from": doc.get("paid_from") or "",
		},
		as_dict=True,
	)
	if existing:
		dup = existing[0]
		frappe.throw(
			_(
				"Only one payment voucher is allowed against a single cheque. "
				"Cheque / Reference No {0} is already used in Payment Entry {1}."
			).format(frappe.bold(ref_no), frappe.bold(dup.name)),
			title=_("Duplicate Cheque Not Allowed"),
		)


def _validate_receive_account_classification(doc):
	if (doc.get("payment_type") or "") != "Receive":
		return
	paid_from = doc.get("paid_from") or ""
	if not _is_donation_income_account(paid_from):
		return
	remarks = (doc.get("remarks") or "").lower()
	if "endowment" in remarks:
		frappe.throw(
			_(
				"Endowment Fund receipts must be recorded under {0}, not under Donation account {1}."
			).format(frappe.bold(ENDOWMENT_ACCOUNT), frappe.bold(paid_from)),
			title=_("Endowment Fund Classification"),
		)
	if "rental income" in remarks or "rent income" in remarks:
		frappe.throw(
			_(
				"Rental Income receipts must be recorded under {0} (Other Income), not under Donation account {1}."
			).format(frappe.bold(RENTAL_INCOME_ACCOUNT), frappe.bold(paid_from)),
			title=_("Rental Income Classification"),
		)


# =====================================================================
# Idempotent System Configuration Sync (run on after_migrate & setup)
# =====================================================================


def sync_accounting_controls_setup():
	"""Idempotently sync DB records for all 7 accounting & voucher controls."""
	_fix_cash_at_bank_account_type()
	_sync_jv_workflow_and_permissions()
	_sync_donation_types_and_categories()
	_sync_voucher_print_formats()
	_sync_forms_workspace_financial_reports()
	frappe.clear_cache()


def _fix_cash_at_bank_account_type():
	if frappe.db.exists("Account", "CASH AT BANK - TIF"):
		acc_type = frappe.db.get_value("Account", "CASH AT BANK - TIF", "account_type") or ""
		if acc_type != "Bank":
			frappe.db.set_value(
				"Account", "CASH AT BANK - TIF", "account_type", "Bank", update_modified=False
			)


def _sync_jv_workflow_and_permissions():
	for state_name in ("Draft", "For Approval", "Rejected By CFO", "Approved", "Rejected"):
		if not frappe.db.exists("Workflow State", state_name):
			frappe.get_doc({"doctype": "Workflow State", "workflow_state_name": state_name}).insert(
				ignore_permissions=True
			)

	for action_name in ("Review", "Approve", "Reject"):
		if not frappe.db.exists("Workflow Action Master", action_name):
			frappe.get_doc(
				{"doctype": "Workflow Action Master", "workflow_action_name": action_name}
			).insert(ignore_permissions=True)

	if frappe.db.exists("Workflow", "Journal Entry"):
		wf = frappe.get_doc("Workflow", "Journal Entry")
	else:
		wf = frappe.get_doc(
			{
				"doctype": "Workflow",
				"workflow_name": "Journal Entry",
				"document_type": "Journal Entry",
				"workflow_state_field": "workflow_state",
			}
		)

	wf.is_active = 1
	wf.override_status = 0
	wf.send_email_alert = 0
	wf.workflow_state_field = "workflow_state"

	wf.set(
		"states",
		[
			{"state": "Draft", "doc_status": "0", "allow_edit": "Accounts User"},
			{"state": "For Approval", "doc_status": "0", "allow_edit": "CFO"},
			{"state": "Rejected By CFO", "doc_status": "0", "allow_edit": "Accounts User"},
			{"state": "Approved", "doc_status": "1", "allow_edit": "CFO"},
			{"state": "Rejected", "doc_status": "2", "allow_edit": "CFO"},
		],
	)
	wf.set(
		"transitions",
		[
			{
				"state": "Draft",
				"action": "Review",
				"next_state": "For Approval",
				"allowed": "Accounts User",
				"allow_self_approval": 1,
			},
			{
				"state": "For Approval",
				"action": "Approve",
				"next_state": "Approved",
				"allowed": "CFO",
				"allow_self_approval": 1,
			},
			{
				"state": "For Approval",
				"action": "Approve",
				"next_state": "Approved",
				"allowed": "COO",
				"allow_self_approval": 1,
			},
			{
				"state": "For Approval",
				"action": "Reject",
				"next_state": "Rejected By CFO",
				"allowed": "CFO",
				"allow_self_approval": 1,
			},
			{
				"state": "For Approval",
				"action": "Reject",
				"next_state": "Rejected By CFO",
				"allowed": "COO",
				"allow_self_approval": 1,
			},
			{
				"state": "Rejected By CFO",
				"action": "Review",
				"next_state": "For Approval",
				"allowed": "Accounts User",
				"allow_self_approval": 1,
			},
			{
				"state": "Approved",
				"action": "Reject",
				"next_state": "Rejected",
				"allowed": "CFO",
				"allow_self_approval": 1,
			},
			{
				"state": "Approved",
				"action": "Reject",
				"next_state": "Rejected",
				"allowed": "COO",
				"allow_self_approval": 1,
			},
		],
	)
	wf.save(ignore_permissions=True)

	# Restrict direct submit on Journal Entry to CFO / COO (remove submit=1 from Accounts User / Accounts Manager)
	for perm_name in frappe.get_all(
		"Custom DocPerm",
		filters={
			"parent": "Journal Entry",
			"permlevel": 0,
			"role": ["in", ["Accounts User", "Accounts Manager"]],
		},
		pluck="name",
	):
		frappe.db.set_value("Custom DocPerm", perm_name, "submit", 0, update_modified=False)

	for approver_role in ("CFO", "COO"):
		if not frappe.db.exists("Role", approver_role):
			continue
		existing_perm = frappe.db.get_value(
			"Custom DocPerm",
			{"parent": "Journal Entry", "permlevel": 0, "role": approver_role},
			"name",
		)
		if existing_perm:
			frappe.db.set_value(
				"Custom DocPerm",
				existing_perm,
				{
					"read": 1,
					"write": 1,
					"create": 1,
					"submit": 1,
					"cancel": 1,
					"amend": 1,
					"print": 1,
					"email": 1,
					"report": 1,
					"export": 1,
					"share": 1,
				},
				update_modified=False,
			)
		else:
			frappe.get_doc(
				{
					"doctype": "Custom DocPerm",
					"parent": "Journal Entry",
					"parenttype": "DocType",
					"parentfield": "permissions",
					"permlevel": 0,
					"role": approver_role,
					"read": 1,
					"write": 1,
					"create": 1,
					"submit": 1,
					"cancel": 1,
					"amend": 1,
					"print": 1,
					"email": 1,
					"report": 1,
					"export": 1,
					"share": 1,
				}
			).insert(ignore_permissions=True)


def _sync_donation_types_and_categories():
	if not frappe.db.exists("DocType", "Donation Type"):
		return

	# Ensure DocField options include Endowment Fund and Other Income
	cat_field = frappe.db.get_value(
		"DocField", {"parent": "Donation Type", "fieldname": "category"}, "name"
	)
	desired_options = "Zakat\nSadaqah\nSponsorship\nGeneral Fund\nProject\nEndowment Fund\nOther Income"
	if cat_field:
		frappe.db.set_value("DocField", cat_field, "options", desired_options, update_modified=False)
	frappe.clear_cache(doctype="Donation Type")

	if frappe.db.exists("Donation Type", "Endowment Fund"):
		frappe.db.set_value(
			"Donation Type",
			"Endowment Fund",
			{
				"category": "Endowment Fund",
				"default_income_account": ENDOWMENT_ACCOUNT,
			},
			update_modified=False,
		)

	if frappe.db.exists("Donation Type", "Rental Income"):
		frappe.db.set_value(
			"Donation Type",
			"Rental Income",
			{
				"category": "Other Income",
				"default_income_account": RENTAL_INCOME_ACCOUNT,
			},
			update_modified=False,
		)

	if frappe.db.exists("DocType", "Donation"):
		# Update Endowment Fund records (including legacy rows explicitly marked as Endowment in remarks)
		frappe.db.sql(
			"""
			UPDATE `tabDonation`
			SET donation_category = 'Endowment Fund'
			WHERE donation_type = 'Endowment Fund'
			   OR (donation_type = 'Rental Income' AND LOWER(IFNULL(remarks, '')) LIKE '%%endowment%%')
			"""
		)
		# Update actual Rental Income records to Other Income
		frappe.db.sql(
			"""
			UPDATE `tabDonation`
			SET donation_category = 'Other Income'
			WHERE donation_type = 'Rental Income'
			  AND LOWER(IFNULL(remarks, '')) NOT LIKE '%%endowment%%'
			"""
		)


def _sync_voucher_print_formats():
	# 1. Payment Entry - 1 & Payment Entry Print
	for pf_name in ("Payment Entry - 1", "Payment Entry Print"):
		if frappe.db.exists("Print Format", pf_name):
			html = frappe.db.get_value("Print Format", pf_name, "html") or ""
			updated = _upgrade_payment_entry_card_html(html)
			if updated != html:
				frappe.db.set_value("Print Format", pf_name, "html", updated, update_modified=False)

	# 2. Secondary Payment Entry print format
	if frappe.db.exists("Print Format", "Payment Entry"):
		html = frappe.db.get_value("Print Format", "Payment Entry", "html") or ""
		updated = _upgrade_payment_entry_simple_html(html)
		if updated != html:
			frappe.db.set_value("Print Format", "Payment Entry", "html", updated, update_modified=False)

	# 3. Journal Entry Print & Journal Entry
	if frappe.db.exists("Print Format", "Journal Entry Print"):
		html = frappe.db.get_value("Print Format", "Journal Entry Print", "html") or ""
		updated = _upgrade_journal_entry_print_html(html)
		if updated != html:
			frappe.db.set_value(
				"Print Format", "Journal Entry Print", "html", updated, update_modified=False
			)

	if frappe.db.exists("Print Format", "Journal Entry"):
		html = frappe.db.get_value("Print Format", "Journal Entry", "html") or ""
		updated = _upgrade_journal_entry_classic_html(html)
		if updated != html:
			frappe.db.set_value("Print Format", "Journal Entry", "html", updated, update_modified=False)

	# 4. Donation Receipt & Donation Print
	receipt_html_path = (
		Path(frappe.get_app_path("donation"))
		/ "donation"
		/ "print_format"
		/ "donation_receipt"
		/ "donation_receipt.html"
	)
	if receipt_html_path.exists() and frappe.db.exists("Print Format", "Donation Receipt"):
		receipt_html = receipt_html_path.read_text(encoding="utf-8")
		frappe.db.set_value(
			"Print Format", "Donation Receipt", "html", receipt_html, update_modified=False
		)

	if frappe.db.exists("Print Format", "Donation Print"):
		html = frappe.db.get_value("Print Format", "Donation Print", "html") or ""
		updated = _upgrade_donation_print_html(html)
		if updated != html:
			frappe.db.set_value("Print Format", "Donation Print", "html", updated, update_modified=False)


def _upgrade_payment_entry_card_html(html: str) -> str:
	replacements = [
		('{{ "%.2f"|format(r.total_amount or 0) }}', "{{ frappe.utils.fmt_money(r.total_amount or 0, currency=None) }}"),
		('{{ "%.2f"|format(r.outstanding_amount or 0) }}', "{{ frappe.utils.fmt_money(r.outstanding_amount or 0, currency=None) }}"),
		('{{ "%.2f"|format(r.allocated_amount or 0) }}', "{{ frappe.utils.fmt_money(r.allocated_amount or 0, currency=None) }}"),
		('{{ "%.2f"|format(gross_amount) }}', "{{ frappe.utils.fmt_money(gross_amount, currency=None) }}"),
		('{{ "%.2f"|format(total_allocated_amount) }}', "{{ frappe.utils.fmt_money(total_allocated_amount, currency=None) }}"),
		('{{ "%.2f"|format(tax_deducted) }}', "{{ frappe.utils.fmt_money(tax_deducted, currency=None) }}"),
		('{{ "%.2f"|format(unallocated_amount) }}', "{{ frappe.utils.fmt_money(unallocated_amount, currency=None) }}"),
		('{{ "%.2f"|format(net_paid_amount) }}', "{{ frappe.utils.fmt_money(net_paid_amount, currency=None) }}"),
		('{{ "%.2f"|format(row_amount) }}', "{{ frappe.utils.fmt_money(row_amount, currency=None) }}"),
	]
	for old, new in replacements:
		html = html.replace(old, new)

	# Upgrade Receipt / Other Income / Endowment Fund heading & classification
	old_labels = """{% if payment_type == "Pay" %}
  {% set from_label = "Paid From" %}
  {% set to_label = "Paid To" %}
{% else %}
  {% set from_label = "Received From" %}
  {% set to_label = "Deposited To" %}
{% endif %}"""
	new_labels = """{% set paid_from_upper = (paid_from or "") | upper %}
{% set remarks_upper = (remarks or "") | upper %}
{% set is_endowment_receipt = (payment_type == "Receive") and (("ENDOWMENT" in paid_from_upper) or ("ENDOWMENT" in remarks_upper)) %}
{% set is_rental_income = (payment_type == "Receive") and (not is_endowment_receipt) and (("RENT INCOME" in paid_from_upper) or ("RENTAL" in remarks_upper) or ("OTHER INCOME" in paid_from_upper)) %}

{% if payment_type == "Pay" %}
  {% set from_label = "Paid From" %}
  {% set to_label = "Paid To" %}
  {% set voucher_heading = "Payment Voucher" %}
  {% set net_summary_label = "Net Paid Amount" %}
{% elif payment_type == "Receive" %}
  {% set from_label = "Received From" %}
  {% set to_label = "Deposited To" %}
  {% set net_summary_label = "Net Received" %}
  {% if doc.docstatus == 1 %}{% set watermark_text = "RECEIVED" %}{% endif %}
  {% if is_rental_income %}
    {% set voucher_heading = "Receipt Voucher — Other Income" %}
  {% elif is_endowment_receipt %}
    {% set voucher_heading = "Receipt Voucher — Endowment Fund" %}
  {% else %}
    {% set voucher_heading = "Receipt Voucher" %}
  {% endif %}
{% else %}
  {% set from_label = "Paid From" %}
  {% set to_label = "Paid To" %}
  {% set voucher_heading = "Payment Voucher" %}
  {% set net_summary_label = "Net Paid Amount" %}
{% endif %}"""
	if "voucher_heading" not in html and old_labels in html:
		html = html.replace(old_labels, new_labels)
		html = html.replace('<div class="type">Payment Voucher</div>', '<div class="type">{{ voucher_heading }}</div>')
		html = html.replace(
			'<div class="summary-label">Net Paid Amount</div>',
			'<div class="summary-label">{{ net_summary_label }}</div>',
		)
		party_anchor = """                <div class="lbl">{{ to_label }}</div>
                <div class="val">{{ paid_to or "—" }}</div>"""
		party_with_class = """                <div class="lbl">{{ to_label }}</div>
                <div class="val">{{ paid_to or "—" }}</div>

                {% if is_rental_income %}
                <div class="lbl">Income Head</div>
                <div class="val">Other Income ({{ paid_from }})</div>
                {% elif is_endowment_receipt %}
                <div class="lbl">Fund Head</div>
                <div class="val">Endowment Fund ({{ paid_from }})</div>
                {% endif %}"""
		html = html.replace(party_anchor, party_with_class)

	return html


def _upgrade_payment_entry_simple_html(html: str) -> str:
	# Fix 0-amount bug when total_allocated_amount is 0 on unallocated receipts/payments + show Other Income
	html = html.replace(
		"frappe.utils.fmt_money(doc.total_allocated_amount, currency=doc.paid_to_account_currency)",
		"frappe.utils.fmt_money((doc.total_allocated_amount or doc.received_amount or doc.paid_amount or 0), currency=doc.paid_to_account_currency)",
	)
	old_title = '<div class="title">Payment Entry</div>'
	new_title = """{% set _pf = (doc.paid_from or '') | upper %}{% set _rm = (doc.remarks or '') | upper %}{% if doc.payment_type == 'Receive' and ('RENT INCOME' in _pf or 'RENTAL' in _rm) and ('ENDOWMENT' not in _pf and 'ENDOWMENT' not in _rm) %}<div class="title">Receipt Voucher — Other Income</div>{% elif doc.payment_type == 'Receive' and ('ENDOWMENT' in _pf or 'ENDOWMENT' in _rm) %}<div class="title">Receipt Voucher — Endowment Fund</div>{% elif doc.payment_type == 'Receive' %}<div class="title">Receipt Voucher</div>{% else %}<div class="title">Payment Voucher</div>{% endif %}"""
	if old_title in html:
		html = html.replace(old_title, new_title)
	return html


def _upgrade_journal_entry_print_html(html: str) -> str:
	html = html.replace('{{ "%.2f"|format(amt) }}', "{{ frappe.utils.fmt_money(amt, currency=None) }}")
	html = html.replace('{{ "%.2f"|format(ns.total) }}', "{{ frappe.utils.fmt_money(ns.total, currency=None) }}")
	# Reset ns.total per copy so ACCOUNTS COPY / RECEIVER COPY do not double/triple the total!
	old_loop = """{# IMPORTANT: Use namespace to FIX TOTAL always #}
{% set ns = namespace(total=0) %}

{# 3 copies #}
{% set copies = ["ORIGINAL", "ACCOUNTS COPY", "RECEIVER COPY"] %}

{% for c in copies %}"""
	new_loop = """{# 3 copies #}
{% set copies = ["ORIGINAL", "ACCOUNTS COPY", "RECEIVER COPY"] %}

{% for c in copies %}
{% set ns = namespace(total=0) %}"""
	if old_loop in html:
		html = html.replace(old_loop, new_loop)

	old_draft = """{% else %}
  {% set status_text = "Draft" %}
  {% set watermark_text = "DRAFT" %}
  {% set stamp_text = "DRAFT" %}
  {% set dot_class = "gray" %}
{% endif %}"""
	new_draft = """{% else %}
  {% set status_text = doc.get("workflow_state") or "Draft" %}
  {% set watermark_text = "PENDING APPROVAL" %}
  {% set stamp_text = "UNAPPROVED (" ~ (doc.get("workflow_state") or "DRAFT") ~ ")" %}
  {% set dot_class = "gray" %}
{% endif %}"""
	if old_draft in html:
		html = html.replace(old_draft, new_draft)
	return html


def _upgrade_journal_entry_classic_html(html: str) -> str:
	html = html.replace(
		'{{ "%.2f"|format(row.debit_in_account_currency) }}',
		"{{ frappe.utils.fmt_money(row.debit_in_account_currency or 0, currency=None) }}",
	)
	html = html.replace(
		'{{ "%.2f"|format(row.credit_in_account_currency) }}',
		"{{ frappe.utils.fmt_money(row.credit_in_account_currency or 0, currency=None) }}",
	)
	html = html.replace(
		'{{ "%.2f"|format(total) }}',
		"{{ frappe.utils.fmt_money(ns.total, currency=None) }}",
	)
	html = html.replace(
		"frappe.utils.money_in_words(total, doc.company_currency)",
		"frappe.utils.money_in_words(ns.total, doc.company_currency)",
	)
	html = html.replace("{% set total = 0 %}", "{% set ns = namespace(total=0) %}")
	html = html.replace(
		"{% set total = total + row.debit_in_account_currency %}",
		"{% set ns.total = ns.total + (row.debit_in_account_currency or 0) %}",
	)
	return html


def _upgrade_donation_print_html(html: str) -> str:
	if "receipt_heading" in html:
		return html
	header_setup = """{% set remarks_lower = (doc.get("remarks") or "") | lower %}
{% set is_endowment = (doc.donation_type == "Endowment Fund") or (doc.donation_category == "Endowment Fund") or ("endowment" in remarks_lower) %}
{% set is_rental_income = (not is_endowment) and ((doc.donation_type == "Rental Income") or (doc.donation_category == "Other Income")) %}
{% if is_rental_income %}
  {% set receipt_heading = "Receipt Voucher — Other Income" %}
  {% set party_label = "Received From" %}
  {% set display_category = "Other Income" %}
{% elif is_endowment %}
  {% set receipt_heading = "Endowment Fund Receipt" %}
  {% set party_label = "Received From" %}
  {% set display_category = "Endowment Fund" %}
{% else %}
  {% set receipt_heading = "Donation Receipt" %}
  {% set party_label = "Donor" %}
  {% set display_category = doc.donation_category or "" %}
{% endif %}
"""
	html = header_setup + html
	html = html.replace('<h1 class="title">Donation Receipt</h1>', '<h1 class="title">{{ receipt_heading }}</h1>')
	html = html.replace(
		"""        {% if doc.donation_category %}
          <span class="pill">{{ doc.donation_category }}</span>
        {% endif %}""",
		"""        {% if display_category and display_category != doc.donation_type %}
          <span class="pill">{{ display_category }}</span>
        {% endif %}""",
	)
	html = html.replace('<div class="label">Donor</div>', '<div class="label">{{ party_label }}</div>')
	return html


def _sync_forms_workspace_financial_reports():
	if not frappe.db.exists("Workspace", "Forms"):
		return

	forms_json_path = (
		Path(frappe.get_app_path("tif_customization"))
		/ "tif_customization"
		/ "workspace"
		/ "forms"
		/ "forms.json"
	)
	if not forms_json_path.exists():
		return

	data = json.loads(forms_json_path.read_text(encoding="utf-8"))
	ws = frappe.get_doc("Workspace", "Forms")
	ws.content = data.get("content") or ws.content
	ws.set("links", data.get("links") or [])
	ws.set("roles", data.get("roles") or [])
	ws.flags.ignore_links = True
	ws.save(ignore_permissions=True)
