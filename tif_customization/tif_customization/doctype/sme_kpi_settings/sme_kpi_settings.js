frappe.ui.form.on("SME KPI Settings", {
	refresh(frm) {
		frm.set_intro(
			__(
				"Change Score Points, Daily Target Points, yearly targets, and weights here. SME reports read these values on the next refresh."
			)
		);
		frm.add_custom_button(__("Load Policy Defaults"), () => {
			frappe.confirm(
				__("Replace the current rows with the SME KPI policy defaults?"),
				() => {
					frappe.call({
						method: "tif_customization.tif_customization.sme_kpi_policy.load_policy_defaults",
						freeze: true,
						callback() {
							frm.reload_doc();
						},
					});
				}
			);
		});
	},
});
