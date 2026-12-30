frappe.pages["dispatch-detail-report"].on_page_load = function (wrapper) {
	const $wrapper = $(wrapper);
	if ($wrapper.find(".ddr-container").length) {
		$wrapper.find(".ddr-container").closest(".layout-main-section").empty();
	}

	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Dispatch & Courier Cost Report"),
		single_column: true,
	});

	new window.DispatchDetailReport(page).make();
};

if (typeof window.DispatchDetailReport === "undefined") {
	window.DispatchDetailReport = class DispatchDetailReport {
	constructor(page) {
		this.page = page;
		this.filters = {
			from_date: frappe.datetime.add_days(frappe.datetime.get_today(), -30),
			to_date: frappe.datetime.get_today(),
			customer: "",
			delivery_mode: "",
			courier: "",
			warehouse: "",
			city: "",
		};
		this.data = { rows: [], summary: {} };
		this.filter_options = {};
	}

	make() {
		this.render_layout();
		this.setup_link_fields();
		this.load_filter_options();
		this.bind_events();
		this.load_data();
	}

	render_layout() {
		this.page.main.html(`
			<div class="ddr-container" style="padding:16px;">
				<div class="filter-section" style="background:#f8f9fa;padding:16px;border-radius:8px;margin-bottom:16px;">
					<div class="row">
						<div class="col-md-2"><div id="ddr-from-date"></div></div>
						<div class="col-md-2"><div id="ddr-to-date"></div></div>
						<div class="col-md-2"><div id="ddr-customer"></div></div>
						<div class="col-md-2">
							<label>${__("Delivery Mode")}</label>
							<select id="ddr-delivery-mode" class="form-control"><option value="">${__("All")}</option></select>
						</div>
						<div class="col-md-2">
							<label>${__("Courier")}</label>
							<select id="ddr-courier" class="form-control"><option value="">${__("All")}</option></select>
						</div>
						<div class="col-md-2">
							<label>${__("Warehouse")}</label>
							<select id="ddr-warehouse" class="form-control"><option value="">${__("All")}</option></select>
						</div>
					</div>
					<div class="row" style="margin-top:10px;">
						<div class="col-md-3">
							<label>${__("City")}</label>
							<select id="ddr-city" class="form-control"><option value="">${__("All Cities")}</option></select>
						</div>
						<div class="col-md-9" style="padding-top:24px;">
							<button class="btn btn-primary btn-sm" id="ddr-apply"><i class="fa fa-filter"></i> ${__("Apply")}</button>
							<button class="btn btn-default btn-sm" id="ddr-reset">${__("Reset")}</button>
							<button class="btn btn-success btn-sm pull-right" id="ddr-export"><i class="fa fa-file-excel-o"></i> ${__("Export")}</button>
						</div>
					</div>
				</div>

				<div class="row" id="ddr-kpis" style="margin-bottom:16px;"></div>

				<h5>${__("Expenses by dispatch method")}</h5>
				<div id="ddr-expenses"></div>
				<div class="table-responsive">
					<table class="table table-bordered table-hover" id="ddr-table">
						<thead>
							<tr>
								<th style="width:28px;"></th>
								<th>${__("Delivery Note")}</th>
								<th>${__("Date")}</th>
								<th>${__("Customer")}</th>
								<th>${__("Ship To Address")}</th>
								<th>${__("Warehouse")}</th>
								<th>${__("Mode")}</th>
								<th>${__("Courier")}</th>
								<th class="text-right">${__("Books")}</th>
								<th class="text-right">${__("Dispatch Expense")}</th>
								<th class="text-right">${__("Books Cost")}</th>
							</tr>
						</thead>
						<tbody id="ddr-tbody">
							<tr><td colspan="11" class="text-center text-muted">${__("Loading...")}</td></tr>
						</tbody>
					</table>
				</div>
			</div>
		`);

		this.from_date_control = frappe.ui.form.make_control({
			parent: this.page.main.find("#ddr-from-date"),
			df: { fieldtype: "Date", label: __("From Date"), fieldname: "from_date" },
			render_input: true,
		});
		this.to_date_control = frappe.ui.form.make_control({
			parent: this.page.main.find("#ddr-to-date"),
			df: { fieldtype: "Date", label: __("To Date"), fieldname: "to_date" },
			render_input: true,
		});
		this.from_date_control.set_value(this.filters.from_date);
		this.to_date_control.set_value(this.filters.to_date);
	}

	setup_link_fields() {
		this.customer_control = frappe.ui.form.make_control({
			parent: this.page.main.find("#ddr-customer"),
			df: {
				fieldtype: "Link",
				options: "Customer",
				label: __("Customer"),
				fieldname: "customer",
			},
			render_input: true,
		});
	}

	load_filter_options() {
		frappe.call({
			method:
				"tif_customization.tif_customization.page.dispatch_detail_report.dispatch_detail_report.get_filter_options",
			callback: (r) => {
				if (!r.message) return;
				this.filter_options = r.message;
				this.populate_select("#ddr-delivery-mode", r.message.delivery_modes || []);
				this.populate_select("#ddr-courier", r.message.couriers || []);
				this.populate_select("#ddr-warehouse", r.message.warehouses || []);
				this.populate_select("#ddr-city", r.message.cities || []);
			},
		});
	}

	populate_select(selector, values) {
		const $el = this.page.main.find(selector);
		values.forEach((v) => $el.append(`<option value="${frappe.utils.escape_html(v)}">${frappe.utils.escape_html(v)}</option>`));
	}

	bind_events() {
		this.page.main.find("#ddr-apply").on("click", () => this.apply_filters());
		this.page.main.find("#ddr-reset").on("click", () => this.reset_filters());
		this.page.main.find("#ddr-export").on("click", () => this.export_csv());
		this.page.main.on("click", ".ddr-toggle", (e) => {
			e.preventDefault();
			const dn = $(e.currentTarget).data("dn");
			const $detail = this.page.main.find(`#ddr-detail-${CSS.escape(dn)}`);
			$detail.toggle();
			const open = $detail.is(":visible");
			this.page.main
				.find(`.ddr-toggle[data-dn="${CSS.escape(dn)}"] i`)
				.toggleClass("fa-chevron-right", !open)
				.toggleClass("fa-chevron-down", open);
			if (open && $(e.currentTarget).hasClass("ddr-courier-link")) {
				const $box = $detail.find(".ddr-courier-box")[0];
				if ($box) $box.scrollIntoView({ behavior: "smooth", block: "nearest" });
			}
		});
	}

	apply_filters() {
		this.filters.from_date = this.from_date_control.get_value();
		this.filters.to_date = this.to_date_control.get_value();
		this.filters.customer = this.customer_control.get_value() || "";
		this.filters.delivery_mode = this.page.main.find("#ddr-delivery-mode").val() || "";
		this.filters.courier = this.page.main.find("#ddr-courier").val() || "";
		this.filters.warehouse = this.page.main.find("#ddr-warehouse").val() || "";
		this.filters.city = this.page.main.find("#ddr-city").val() || "";
		this.load_data();
	}

	reset_filters() {
		this.filters = {
			from_date: frappe.datetime.add_days(frappe.datetime.get_today(), -30),
			to_date: frappe.datetime.get_today(),
			customer: "",
			delivery_mode: "",
			courier: "",
			warehouse: "",
			city: "",
		};
		this.from_date_control.set_value(this.filters.from_date);
		this.to_date_control.set_value(this.filters.to_date);
		this.customer_control.set_value("");
		this.page.main.find("#ddr-delivery-mode, #ddr-courier, #ddr-warehouse, #ddr-city").val("");
		this.load_data();
	}

	load_data() {
		const $tbody = this.page.main.find("#ddr-tbody");
		$tbody.html(`<tr><td colspan="11" class="text-center text-muted">${__("Loading...")}</td></tr>`);

		frappe.call({
			method:
				"tif_customization.tif_customization.page.dispatch_detail_report.dispatch_detail_report.get_dispatch_detail_data",
			args: { filters: this.filters },
			freeze: true,
			freeze_message: __("Loading dispatch details..."),
			callback: (r) => {
				if (r.message?.error) {
					frappe.msgprint({ title: __("Error"), message: r.message.error, indicator: "red" });
					return;
				}
				this.data = r.message || { rows: [], summary: {} };
				this.render_kpis();
				this.render_expense_methods();
				this.render_table();
			},
		});
	}

	render_expense_methods() {
		const $wrap = this.page.main.find("#ddr-expenses").empty();
		const methods = new Map();
		for (const mode of this.filters.delivery_mode ? [this.filters.delivery_mode] : ["Courier", "Transport", "By Hand"]) {
			methods.set(mode, []);
		}
		for (const row of this.data.rows) {
			const mode = row.delivery_mode || __("Unspecified");
			if (!methods.has(mode)) methods.set(mode, []);
			methods.get(mode).push(row);
		}
		const $buttons = $("<div class='d-flex flex-wrap mb-3' style='gap:12px'>").appendTo($wrap);
		const $details = $("<div class='table-responsive mb-3' style='max-height:55vh'>").appendTo($wrap);
		for (const [mode, rows] of methods) {
			const total = rows.reduce((n, r) => n + flt(r.courier_payable), 0);
			const $btn = $("<button type='button' class='btn btn-default text-left p-3' style='flex:1' aria-expanded='false'>").appendTo($buttons);
			$("<strong class='d-block'>").text(mode + " · " + this.fmt_currency(total)).appendTo($btn);
			$("<span class='small'>").text(__("{0} delivery notes · View expenses", [rows.length])).appendTo($btn);
			$btn.prop("disabled", !rows.length).on("click", () => {
				const open = $btn.attr("aria-expanded") === "true";
				$buttons.children().attr("aria-expanded", "false").removeClass("active");
				$details.empty();
				if (open) return;
				$btn.attr("aria-expanded", "true").addClass("active");
				const esc = str => frappe.utils.escape_html(String(str || "—"));
				const body = rows.map(r => {
					const journals = [...new Set(r.courier_jv_entries.map(j => j.journal_entry))];
					const links = journals.map(j => `<a href="/app/journal-entry/${encodeURIComponent(j)}">${esc(j)}</a>`).join(", ");
					const legs = (r.transport_legs || []).map(t =>
						`${esc(t.pickup)} → ${esc(t.drop_off)} · ${esc(t.vehicle)} · ${this.fmt_currency(t.amount)}`).join("<br>");
					return `<tr>
						<td><a href="/app/delivery-note/${encodeURIComponent(r.delivery_note_no)}">${esc(r.delivery_note_no)}</a>
							${r.is_return ? __("Return") : ""}<br>${esc(frappe.datetime.str_to_user(r.posting_date))}</td>
						<td>${esc(r.customer_name)}<br>${esc([r.city,r.province].filter(Boolean).join(", "))}</td>
						<td>${legs || esc([r.courier,r.courier_service,r.courier_mode_of_payment].filter(Boolean).join(" · "))}</td>
						<td>${this.expense_source(r)}<br>${links}</td>
						<td class="text-right">${this.fmt_currency(r.courier_payable)}</td></tr>`;
				}).join("");
				$details.html(`<table class="table table-bordered table-sm">
					<thead><tr><th>${__("Delivery Note / Date")}</th><th>${__("Customer / Destination")}</th>
					<th>${__("Service / Route")}</th><th>${__("Charge source")}</th><th class="text-right">${__("Expense")}</th></tr></thead>
					<tbody>${body}</tbody><tfoot><tr><th colspan="4">${esc(mode)} · ${__("Total")}</th>
					<th class="text-right">${this.fmt_currency(total)}</th></tr></tfoot></table>`);
			});
		}
	}

	expense_source(row) {
		if (row.courier_expense_source === "jv") return __("Journal Entry (actual)");
		if (row.courier_expense_source === "transport") return __("Transport Charges");
		if (row.courier_expense_source === "delivery_rate") return __("Delivery Note rate");
		return __("No charge recorded");
	}

	render_kpis() {
		const s = this.data.summary || {};
		const cards = [
			{ label: __("Delivery Notes"), value: s.total_delivery_notes || 0, color: "#0F62FE" },
			{ label: __("Total Books"), value: this.fmt_num(s.total_books), color: "#198038" },
			{ label: __("Dispatch Expense"), value: this.fmt_currency(s.total_courier_payable), color: "#DA1E28", hint: __("Journal entries, delivery rates or transport charges") },
			{ label: __("Total Books Cost"), value: this.fmt_currency(s.total_books_cost), color: "#8A3FFC" },
		];

		this.page.main.find("#ddr-kpis").html(
			cards
				.map(
					(c) => `
				<div class="col-md-3 col-sm-6 col-xs-6" style="margin-bottom:8px;">
					<div style="background:#fff;border-left:4px solid ${c.color};padding:12px 14px;border-radius:6px;box-shadow:0 1px 3px rgba(0,0,0,.08);">
						<div style="font-size:11px;color:#666;text-transform:uppercase;">${c.label}</div>
						<div style="font-size:20px;font-weight:600;margin-top:4px;">${c.value}</div>
						${c.hint ? `<div style="font-size:10px;color:#888;margin-top:4px;">${c.hint}</div>` : ""}
					</div>
				</div>`
				)
				.join("")
		);
	}

	render_table() {
		const rows = this.data.rows || [];
		const $tbody = this.page.main.find("#ddr-tbody");

		if (!rows.length) {
			$tbody.html(`<tr><td colspan="11" class="text-center text-muted">${__("No records found")}</td></tr>`);
			return;
		}

		$tbody.empty();
		rows.forEach((row) => {
			const dn = row.delivery_note_no;
			const returnBadge = row.is_return
				? ` <span class="label label-warning" title="${__("Return against")} ${frappe.utils.escape_html(row.return_against || "")}">${__("Return")}</span>`
				: "";
			const dn_link = `<a href="/app/delivery-note/${encodeURIComponent(dn)}">${frappe.utils.escape_html(dn)}</a>${returnBadge}`;
			const qtyDisplay =
				flt(row.total_books) !== 0 ? row.total_books : row.total_qty;

			$tbody.append(`
				<tr class="ddr-main-row">
					<td><button class="btn btn-xs btn-default ddr-toggle" data-dn="${frappe.utils.escape_html(dn)}"><i class="fa fa-chevron-right"></i></button></td>
					<td>${dn_link}</td>
					<td>${frappe.datetime.str_to_user(row.posting_date)}</td>
					<td>${frappe.utils.escape_html(row.customer_name || "")}</td>
					<td style="max-width:220px;white-space:normal;font-size:12px;">${frappe.utils.escape_html(row.shipping_address || "")}</td>
					<td style="font-size:12px;">${frappe.utils.escape_html(row.warehouses_label || "")}</td>
					<td>${frappe.utils.escape_html(row.delivery_mode || "")}</td>
					<td style="font-size:12px;">${frappe.utils.escape_html([row.courier, row.courier_service].filter(Boolean).join(" / "))}</td>
					<td class="text-right">${this.fmt_num(qtyDisplay)}</td>
					<td class="text-right">
						${
							flt(row.courier_payable) > 0
								? `<a href="#" class="ddr-toggle ddr-courier-link" data-dn="${frappe.utils.escape_html(dn)}" title="${__("Click for dispatch charge details")}">${this.fmt_currency(row.courier_payable)}</a>`
								: this.fmt_currency(row.courier_payable)
						}
					</td>
					<td class="text-right"><strong>${this.fmt_currency(row.books_cost)}</strong></td>
				</tr>
				<tr id="ddr-detail-${frappe.utils.escape_html(dn)}" style="display:none;">
					<td colspan="11" style="background:#fafbfc;padding:0;">
						${this.render_item_drilldown(row)}
					</td>
				</tr>
			`);
		});
	}

	render_item_drilldown(row) {
		const items = row.items || [];
		const hasCourierCharges =
			flt(row.courier_payable) > 0 ||
			flt(row.delivery_rate) > 0 ||
			flt(row.transport_charges) > 0 ||
			flt(row.jv_courier_amount) > 0 ||
			(row.courier_jv_entries || []).length > 0 ||
			["Courier", "Transport"].includes(row.delivery_mode || "");

		const item_rows = items.length
			? items
					.map(
						(it) => `
			<tr>
				<td>${frappe.utils.escape_html(it.item_code || "")}</td>
				<td>${frappe.utils.escape_html(it.item_name || "")}</td>
				<td><span class="label label-default">${frappe.utils.escape_html(it.book_type || "")}</span></td>
				<td>${frappe.utils.escape_html(it.warehouse || "")}</td>
				<td class="text-right">${this.fmt_num(it.qty)}</td>
				<td class="text-right">${this.fmt_num(it.custom_cartons)}</td>
				<td class="text-right">${this.fmt_currency(it.unit_cost)}</td>
				<td class="text-right">${this.fmt_currency(it.book_cost)}</td>
			</tr>`
					)
					.join("")
			: `<tr><td colspan="8" class="text-muted text-center">${__("No book lines")}</td></tr>`;

		const meta = [
			row.city && `${__("City")}: ${row.city}`,
			row.area && `${__("Area")}: ${row.area}`,
			row.province && `${__("Province")}: ${row.province}`,
		]
			.filter(Boolean)
			.join(" · ");

		return `
			<div style="padding:12px 16px;">
				${meta ? `<div style="font-size:12px;color:#555;margin-bottom:10px;">${frappe.utils.escape_html(meta)}</div>` : ""}
				${hasCourierCharges ? this.render_courier_charges_detail(row) : ""}
				<div style="font-size:12px;font-weight:600;margin:4px 0 8px;color:#334155;">${__("Books / Items")}</div>
				<table class="table table-condensed table-bordered" style="margin:0;background:#fff;">
					<thead>
						<tr style="background:#eef2f6;">
							<th>${__("Item Code")}</th>
							<th>${__("Book / Item")}</th>
							<th>${__("Type")}</th>
							<th>${__("Warehouse")}</th>
							<th class="text-right">${__("Qty")}</th>
							<th class="text-right">${__("Cartons")}</th>
							<th class="text-right">${__("Unit Cost")}</th>
							<th class="text-right">${__("Book Cost")}</th>
						</tr>
					</thead>
					<tbody>${item_rows}</tbody>
				</table>
			</div>`;
	}

	render_courier_charges_detail(row) {
		const jvRows = row.courier_jv_entries || [];
		const sourceLabel = this.expense_source(row);

		const jvTable = jvRows.length
			? `
			<table class="table table-condensed table-bordered" style="margin:8px 0 0;background:#fff;font-size:12px;">
				<thead>
					<tr style="background:#fee2e2;">
						<th>${__("Journal Entry")}</th>
						<th>${__("Date")}</th>
						<th>${__("Account")}</th>
						<th class="text-right">${__("Amount")}</th>
					</tr>
				</thead>
				<tbody>
					${jvRows
						.map(
							(jv) => `
					<tr>
						<td><a href="/app/journal-entry/${encodeURIComponent(jv.journal_entry)}">${frappe.utils.escape_html(jv.journal_entry)}</a></td>
						<td>${jv.posting_date ? frappe.datetime.str_to_user(jv.posting_date) : "—"}</td>
						<td>${frappe.utils.escape_html(jv.account || "")}</td>
						<td class="text-right">${this.fmt_currency(jv.amount)}</td>
					</tr>`
						)
						.join("")}
				</tbody>
			</table>`
			: `<div style="font-size:12px;color:#64748b;margin-top:6px;">${
					flt(row.courier_payable) > 0
						? __("No Journal Entry posted yet — using Delivery Rate / Transport Charges.")
						: __("No courier charges posted for this Delivery Note.")
				}</div>`;

		return `
			<div class="ddr-courier-box" style="margin-bottom:14px;padding:12px;border:1px solid #fecaca;border-radius:8px;background:#fff7f7;">
				<div style="display:flex;flex-wrap:wrap;gap:8px 18px;align-items:baseline;margin-bottom:6px;">
					<div style="font-size:13px;font-weight:700;color:#b91c1c;">${__("Dispatch Charges")}</div>
					<div style="font-size:12px;color:#7f1d1d;">
						${__("Payable")}: <strong>${this.fmt_currency(row.courier_payable)}</strong>
						· ${__("Source")}: ${frappe.utils.escape_html(sourceLabel)}
					</div>
				</div>
				<table class="table table-condensed" style="margin:0;background:transparent;font-size:12px;">
					<tbody>
						<tr>
							<td style="border:0;padding:2px 8px 2px 0;width:160px;color:#64748b;">${__("Courier")}</td>
							<td style="border:0;padding:2px 0;">${frappe.utils.escape_html([row.courier, row.courier_service].filter(Boolean).join(" / ") || "—")}</td>
							<td style="border:0;padding:2px 8px 2px 16px;width:160px;color:#64748b;">${__("Payment Mode")}</td>
							<td style="border:0;padding:2px 0;">${frappe.utils.escape_html(row.courier_mode_of_payment || "—")}</td>
						</tr>
						<tr>
							<td style="border:0;padding:2px 8px 2px 0;color:#64748b;">${__("Delivery Rate (DN)")}</td>
							<td style="border:0;padding:2px 0;">${this.fmt_currency(row.delivery_rate)}</td>
							<td style="border:0;padding:2px 8px 2px 16px;color:#64748b;">${__("Transport Charges")}</td>
							<td style="border:0;padding:2px 0;">${this.fmt_currency(row.transport_charges)}</td>
						</tr>
						<tr>
							<td style="border:0;padding:2px 8px 2px 0;color:#64748b;">${__("JV Courier Amount")}</td>
							<td style="border:0;padding:2px 0;" colspan="3"><strong>${this.fmt_currency(row.jv_courier_amount)}</strong></td>
						</tr>
					</tbody>
				</table>
				${jvTable}
			</div>`;
	}

	export_csv() {
		const rows = this.data.rows || [];
		if (!rows.length) {
			frappe.msgprint(__("No data to export"));
			return;
		}

		const lines = [
			[
				"Delivery Note",
				"Date",
				"Customer",
				"Address",
				"City",
				"Area",
				"Warehouse",
				"Delivery Mode",
				"Courier",
				"Item Code",
				"Item Name",
				"Book Type",
				"Item Warehouse",
				"Qty",
				"Cartons",
				"Unit Cost",
				"Book Cost",
				"Charge source",
				"Dispatch Expense",
				"DN Books Cost",
			].join(","),
		];

		rows.forEach((row) => {
			(row.items?.length ? row.items : [{}]).forEach((it, index) => {
				lines.push(
					[
						row.delivery_note_no,
						row.posting_date,
						this.csv_cell(row.customer_name),
						this.csv_cell(row.shipping_address),
						this.csv_cell(row.city),
						this.csv_cell(row.area),
						this.csv_cell(row.warehouses_label),
						this.csv_cell(row.delivery_mode),
						this.csv_cell(row.courier),
						this.csv_cell(it.item_code),
						this.csv_cell(it.item_name),
						this.csv_cell(it.book_type),
						this.csv_cell(it.warehouse),
						it.qty || 0,
						it.custom_cartons || 0,
						it.unit_cost || 0,
						it.book_cost || 0,
						this.csv_cell(this.expense_source(row)),
						index === 0 ? row.courier_payable || 0 : "",
						index === 0 ? row.books_cost || 0 : "",
					].join(",")
				);
			});
		});

		const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
		const url = URL.createObjectURL(blob);
		const a = document.createElement("a");
		a.href = url;
		a.download = `dispatch-detail-${frappe.datetime.get_today()}.csv`;
		a.click();
		URL.revokeObjectURL(url);
	}

	csv_cell(val) {
		const s = String(val == null ? "" : val).replace(/"/g, '""');
		return `"${s}"`;
	}

	fmt_currency(val) {
		return format_currency(flt(val), frappe.defaults.get_default("currency"));
	}

	fmt_num(val) {
		return format_number(flt(val), null, 0);
	}
	};
}
