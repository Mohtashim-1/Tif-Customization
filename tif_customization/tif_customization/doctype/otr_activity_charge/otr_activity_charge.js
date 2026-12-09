frappe.ui.form.on("OTR Activity Charge", {
	async setup(frm) {
		await frappe.model.with_doctype("Field Visit");
		const field = frappe.meta.get_docfield("Field Visit", "type");
		frm.set_df_property("activity_type", "options", field.options);
	},
});
