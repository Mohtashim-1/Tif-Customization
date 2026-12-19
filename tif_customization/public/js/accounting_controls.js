// Copyright (c) 2026, TIF and contributors
// Client-side guidance for Journal Entry & Payment Entry controls.

frappe.ui.form.on("Journal Entry", {
	refresh(frm) {
		if (frm.doc.docstatus === 0 && !frm.doc.bank_deposit) {
			frm.set_intro(
				__(
					"Note: Journal Vouchers cannot be used for making payments (use Payment Entry instead), and require CFO / COO approval before posting."
				),
				"blue"
			);
			frm.add_custom_button(__("Open Payment Entry"), () => {
				frappe.new_doc("Payment Entry", { payment_type: "Pay", company: frm.doc.company });
			});
		}
	},

	voucher_type(frm) {
		if (
			["Cash Entry", "Bank Entry"].includes(frm.doc.voucher_type) &&
			!frm.doc.bank_deposit
		) {
			frappe.msgprint({
				title: __("JV Payment Restriction"),
				indicator: "red",
				message: __(
					"Journal Vouchers cannot be used for making payments. Please use Payment Entry instead."
				),
			});
			frm.set_value("voucher_type", "Journal Entry");
		}
	},
});
