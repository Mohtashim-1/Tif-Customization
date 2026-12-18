frappe.pages["supervisor-target-ba"].on_page_load = function (wrapper) {
	new SupervisorTargetBasePage(wrapper);
};

class SupervisorTargetBasePage {
	constructor(wrapper) {
		this.page = frappe.ui.make_app_page({
			parent: wrapper,
			title: __("Supervisors Target Base - KPIs"),
			single_column: true,
		});
		this.setup_layout();
		this.setup_filters();
		this.bind_actions();
		this.setup_supervisor_autocomplete();
		this.load_data();
	}

	setup_layout() {
		this.body = $(`
			<div class="stb-root">
				<style>
					.stb-root{padding:12px 12px 28px;max-width:1600px;margin:0 auto}
					.stb-filters{background:#f8fafc;border:1px solid #e5e7eb;border-radius:10px;padding:12px 14px;margin-bottom:14px}
					.stb-note{font-size:12px;color:#64748b;margin:8px 0 12px;line-height:1.45}
					.stb-table-wrap{overflow:auto;margin-bottom:14px}
					.stb-table{border-collapse:collapse;width:100%;font-size:12px;background:#fff}
					.stb-table th,.stb-table td{border:1px solid #000;padding:5px 6px;vertical-align:middle;text-align:center}
					.stb-table .left{text-align:left}
					.stb-table thead th{background:#e8eef7;font-weight:700}
					.stb-sheet-wrap{overflow:auto;margin-bottom:14px}
					.stb-sheet{border-collapse:collapse;width:100%;min-width:1400px;font-size:12px;font-family:Calibri,Arial,sans-serif;background:#fff}
					.stb-sheet th,.stb-sheet td{border:1px solid #000;padding:5px 6px;vertical-align:middle;text-align:center}
					.stb-sheet .left{text-align:left}
					.stb-sheet .hdr-title{background:#d6dce4;font-weight:700;font-size:28px;padding:10px}
					.stb-sheet .hdr-sub{background:#e9edf4;font-weight:700;font-size:22px;padding:8px}
					.stb-sheet .region-tan{background:#d6dce4;font-weight:700;font-size:16px}
					.stb-sheet .region-blue{background:#ddebf7;font-weight:700;font-size:16px}
					.stb-sheet .col-tan{background:#f2f2f2}
					.stb-sheet .col-blue{background:#eef4fb}
					.stb-sheet .col-hdr{background:#d9d9d9;font-weight:700;font-size:12px}
					.stb-sheet .row-header td{font-weight:700;background:#f2f2f2}
					.stb-sheet .row-bold td{font-weight:700}
					.stb-sheet .actual-cell{font-weight:700}
					.stb-sheet .focus{outline:2px solid #1b5e3b}
					.stb-green{background:#c6efce;font-weight:700}
					.stb-tier{background:#00b050;color:#fff;font-weight:800}
					.stb-bottom{display:grid;grid-template-columns:1.2fr 1fr;gap:16px;margin:0 0 14px}
					.stb-title{font-size:14px;font-weight:700;margin:4px 0 8px}
					.stb-meta{font-size:12px;color:#64748b;margin:0 0 12px}
					.stb-sign{width:100%;margin-top:8px;font-size:12px;border-collapse:collapse}
					.stb-sign td{padding:8px 10px}
					.stb-sign .lbl{font-weight:700;width:220px;text-align:left}
					.stb-sign .box{border:1px solid #000;min-width:280px;height:32px;text-align:left}
					.stb-footnote{font-size:11px;margin-top:12px}
					@media (max-width:900px){.stb-bottom{grid-template-columns:1fr}}
					@media print{
						.page-head,.navbar,.stb-filters,.no-print{display:none!important}
						body{-webkit-print-color-adjust:exact;print-color-adjust:exact}
					}
				</style>
				<div class="stb-filters no-print">
					<div class="d-flex justify-content-between align-items-center mb-2">
						<strong>${__("Supervisors Target Base - KPIs")}</strong>
						<div>
							<button class="btn btn-sm btn-primary stb-apply">${__("Apply")}</button>
							<button class="btn btn-sm btn-default stb-reset">${__("Reset")}</button>
							<button class="btn btn-sm btn-default stb-print"><i class="fa fa-print"></i> ${__("Print")}</button>
						</div>
					</div>
					<div class="row">
						<div class="col-md-3 mb-2" data-field="supervisor"></div>
						<div class="col-md-2 mb-2" data-field="from_date"></div>
						<div class="col-md-2 mb-2" data-field="to_date"></div>
						<div class="col-md-2 mb-2" data-field="working_days"></div>
					</div>
					<p class="stb-note mb-0">
						${__("Leave Supervisor blank to include all supervisors.")}
						${__("Working days auto-exclude Sunday, gazetted holidays and approved leave (leave blank to auto-calc).")}
						${__("Overall = 70% activity + 30% outcome. Activity points = visits / workshops / meetings / SME visits.")}
					</p>
				</div>
				<div class="stb-body"></div>
			</div>
		`);
		$(this.page.body).empty().append(this.body);
	}

	make_filter(df) {
		const $slot = this.body.find(`[data-field="${df.fieldname}"]`);
		const control = frappe.ui.form.make_control({
			parent: $slot.get(0),
			df: { ...df },
			render_input: true,
		});
		control.refresh();
		if (df.default !== undefined && df.default !== null) control.set_value(df.default);
		return control;
	}

	setup_filters() {
		const today = frappe.datetime.get_today();
		this.filters = {
			supervisor: this.make_filter({
				label: __("Supervisor"),
				fieldname: "supervisor",
				fieldtype: "Autocomplete",
				options: [],
				default: "",
			}),
			from_date: this.make_filter({
				label: __("From Date"),
				fieldname: "from_date",
				fieldtype: "Date",
				default: frappe.datetime.month_start(today),
				reqd: 1,
			}),
			to_date: this.make_filter({
				label: __("To Date"),
				fieldname: "to_date",
				fieldtype: "Date",
				default: today,
				reqd: 1,
			}),
			working_days: this.make_filter({
				label: __("Working Days"),
				fieldname: "working_days",
				fieldtype: "Int",
				description: __("Leave blank to auto-calc"),
			}),
		};
	}

	setup_supervisor_autocomplete() {
		this.filters.supervisor.df.get_query = () => ({
			query:
				"tif_customization.tif_customization.page.supervisor_target_ba.supervisor_target_ba.get_supervisor_options",
		});
		this.filters.supervisor.refresh();
	}

	bind_actions() {
		this.body.find(".stb-apply").on("click", () => this.load_data());
		this.body.find(".stb-print").on("click", () => window.print());
		this.body.find(".stb-reset").on("click", () => {
			const today = frappe.datetime.get_today();
			this.filters.supervisor.set_value("");
			this.filters.from_date.set_value(frappe.datetime.month_start(today));
			this.filters.to_date.set_value(today);
			this.filters.working_days.set_value("");
			this.load_data();
		});
		if (this.page && this.page.set_primary_action) {
			this.page.set_primary_action(__("Refresh"), () => this.load_data(), "refresh");
		}
	}

	get_filter_values() {
		const from_date = this.filters.from_date.get_value();
		const to_date = this.filters.to_date.get_value();
		if (!from_date || !to_date) {
			frappe.msgprint(__("Please set From Date and To Date."));
			return null;
		}
		if (frappe.datetime.str_to_obj(from_date) > frappe.datetime.str_to_obj(to_date)) {
			frappe.msgprint(__("From Date cannot be after To Date."));
			return null;
		}
		return {
			supervisor: (this.filters.supervisor.get_value() || "").trim(),
			from_date,
			to_date,
			working_days: cint(this.filters.working_days.get_value()) || 0,
		};
	}

	load_data() {
		const filters = this.get_filter_values();
		if (!filters) return;
		this.body.find(".stb-body").html(`<div class="text-muted p-3">${__("Loading...")}</div>`);
		frappe.call({
			method:
				"tif_customization.tif_customization.page.supervisor_target_ba.supervisor_target_ba.get_report_data",
			args: { filters },
			freeze: true,
			freeze_message: __("Loading supervisor KPI..."),
			callback: (r) => this.render_report(r.message || {}),
			error: () => {
				this.body
					.find(".stb-body")
					.html(`<div class="text-danger p-3">${__("Failed to load supervisor KPI.")}</div>`);
			},
		});
	}

	esc(v) {
		return frappe.utils.escape_html(v == null ? "" : String(v));
	}

	fmt(val, precision) {
		if (val === null || val === undefined || val === "") return "";
		const p = precision != null ? precision : 0;
		return format_number(val, null, { precision: p });
	}

	fmt_pct(val) {
		if (val === null || val === undefined || val === "") return "";
		return `${format_number(val, null, { precision: 2 })}%`;
	}

	pct_cls(v) {
		return flt(v) < 50 ? "stb-low" : "stb-ok";
	}

	activity_keys() {
		return new Set([
			"individual_school_visits",
			"workshop",
			"meetings",
			"school_visits_with_smes",
			"monthly_meeting_with_smes",
		]);
	}

	outcome_keys() {
		return new Set(["invitation", "enrolment_of_volunteers"]);
	}

	task_category(row) {
		if (this.outcome_keys().has(row.key)) return __("Outcome");
		if (this.activity_keys().has(row.key)) return __("Core Responsibility");
		return __("Administrative");
	}

	dash(val) {
		if (val === null || val === undefined || val === "") return "-";
		return this.fmt(val, Number.isInteger(Number(val)) ? 0 : 2);
	}

	cellText(val) {
		if (val === null || val === undefined || val === "") return "";
		if (typeof val === "string") return this.esc(val);
		return this.fmt(val, Number.isInteger(Number(val)) ? 0 : 2);
	}

	regionCells(region, cell, showActual) {
		const cls = region.theme === "blue" ? "col-blue" : "col-tan";
		const actual = showActual && cell.actual != null
			? `<div class="actual-cell">${__("Act")}: ${this.fmt(cell.actual)}</div>`
			: "";
		const perDay = `<span>${this.cellText(cell.per_day_target)}</span>${actual}`;
		const points = this.cellText(cell.points);
		const yearly = this.cellText(cell.yearly);
		if (region.order === "punjab") {
			return `<td class="${cls}">${points}</td><td class="${cls}">${perDay}</td><td class="${cls}">${yearly}</td>`;
		}
		return `<td class="${cls}">${perDay}</td><td class="${cls}">${points}</td><td class="${cls}">${yearly}</td>`;
	}

	render_sheet(data) {
		const regions = data.regions || [];
		const regionHeader = regions
			.map((region) => {
				const focus = data.focus_region === region.key ? " focus" : "";
				return `<th colspan="3" class="${region.theme === "blue" ? "region-blue" : "region-tan"}${focus}">${this.esc(region.label)}</th>`;
			})
			.join("");
		const subHeader = regions
			.map((region) => {
				const cls = region.theme === "blue" ? "col-blue" : "col-tan";
				const labels = region.order === "punjab"
					? [__("Points of each Category"), __("Per Day Target"), __("Yearly Compulsory Target")]
					: [__("Per Day Target"), __("Points of each Category"), __("Yearly Compulsory Target")];
				return labels.map((label) => `<th class="${cls} col-hdr">${label}</th>`).join("");
			})
			.join("");
		const rows = (data.sheet_rows || [])
			.map((row) => {
				const cells = regions
					.map((region) => this.regionCells(region, (row.regions || {})[region.key] || {}, region.show_actual && !row.is_header))
					.join("");
				return `<tr class="${row.is_header ? "row-header" : ""}">
					<td class="left">${this.esc(row.label)}</td>
					<td>${this.esc(row.category || "")}</td>
					${cells}
				</tr>`;
			})
			.join("");
		const summary = (data.summary_rows || [])
			.map((row) => {
				const cells = regions
					.map((region) => {
						const cls = region.theme === "blue" ? "col-blue" : "col-tan";
						return `<td colspan="3" class="${cls}">${this.cellText((row.values || {})[region.key])}</td>`;
					})
					.join("");
				return `<tr class="${row.bold ? "row-bold" : ""}"><td class="left" colspan="2">${this.esc(row.label)}</td>${cells}</tr>`;
			})
			.join("");
		const colSpan = 2 + regions.length * 3;
		const footnotes = (data.footnotes || []).map((note) => `<div>${this.esc(note)}</div>`).join("");
		return `
			<div class="stb-sheet-wrap">
				<table class="stb-sheet">
					<tr><th colspan="${colSpan}" class="hdr-title">${this.esc(data.foundation_title || __("The ILM Foundation"))}</th></tr>
					<tr><th colspan="${colSpan}" class="hdr-sub">${this.esc(data.sheet_title || __("Supervisors Target Base - KPIs"))}</th></tr>
					<tr>
						<th class="col-hdr left">${__("Particulars")}</th>
						<th class="col-hdr">${__("Task Category")}</th>
						${regionHeader}
					</tr>
					<tr>
						<th class="col-hdr"></th>
						<th class="col-hdr"></th>
						${subHeader}
					</tr>
					${rows}
					${summary}
				</table>
			</div>
			<div class="stb-footnote">${footnotes}</div>
		`;
	}

	render_month_rows(data) {
		return (data.months || [])
			.map((m) => {
				const score = m.score == null ? "" : this.fmt(m.score, 2);
				const pct = m.percent == null ? "" : this.fmt_pct(m.percent);
				return `<tr>
					<td class="left">${this.esc(m.label)}</td>
					<td>${score}</td>
					<td>${pct}</td>
				</tr>`;
			})
			.join("");
	}

	render_increment_table(data) {
		const scale = data.increment_scale || [];
		const current = ((data.increment_tier || {}).label || "").toLowerCase();
		const heads = scale
			.map((r) => {
				const cls = (r.label || "").toLowerCase() === current ? "stb-tier" : "";
				return `<th class="${cls}">${this.esc(r.label)}</th>`;
			})
			.join("");
		const cells = scale
			.map((r) => {
				const cls = (r.label || "").toLowerCase() === current ? "stb-tier" : "";
				return `<td class="${cls}">${this.esc(r.increment)}</td>`;
			})
			.join("");
		return `<table class="stb-sheet">
			<tr><th class="left">${__("Achivement")}</th>${heads}</tr>
			<tr><td class="left">${__("Annual Increament (Performace base)")}</td>${cells}</tr>
		</table>`;
	}

	render_monthly_sections(data) {
		return `
			<div class="stb-bottom">
				<div>
					<table class="stb-sheet">
						<tr>
							<th class="left">${__("Month")}</th>
							<th>${__("Monthly Score")}</th>
							<th>${__("Percentage")}</th>
						</tr>
						${this.render_month_rows(data)}
						<tr class="row-bold">
							<td class="left">${__("Total")}</td>
							<td>20</td>
							<td></td>
						</tr>
					</table>
				</div>
				<div>
					<table class="stb-sign">
						<tr><td class="lbl">${__("Supervisor Name")}</td><td class="box">${this.esc(data.supervisor_label || "")}</td></tr>
						<tr><td class="lbl">${__("Supervisor Signature")}</td><td class="box"></td></tr>
						<tr><td class="lbl">${__("Line Manager Signature")}</td><td class="box"></td></tr>
					</table>
					${this.render_increment_table(data)}
					<table class="stb-sheet" style="margin-top:8px">
						<tr>
							<td class="left"><strong>${this.esc(data.reward_note || "")}</strong></td>
							<td>${this.esc(data.reward_value || "")}</td>
						</tr>
					</table>
				</div>
			</div>
		`;
	}

	render_field_staff(data) {
		const rows = (data.field_staff || [])
			.map(
				(row) => `<tr>
					<td class="left">${this.esc(row.employee_name || row.name || "")}</td>
					<td>${this.esc(row.user_id || "")}</td>
					<td>${this.esc(row.department || "")}</td>
					<td>${this.esc(row.designation || "")}</td>
				</tr>`
			)
			.join("");
		return `
			<div class="stb-title">${__("Supervisor Field Staff")} (${this.fmt(data.field_staff_count)})</div>
			<div class="stb-table-wrap">
				<table class="stb-table">
					<thead>
						<tr>
							<th class="left">${__("Employee")}</th>
							<th>${__("User")}</th>
							<th>${__("Department")}</th>
							<th>${__("Designation")}</th>
						</tr>
					</thead>
					<tbody>
						${
							rows ||
							`<tr><td colspan="4" class="text-muted">${__(
								"No active field staff found for this supervisor."
							)}</td></tr>`
						}
					</tbody>
				</table>
			</div>
		`;
	}

	render_report(data) {
		this.body.find(".stb-body").html(`
			${this.render_sheet(data)}
			${this.render_monthly_sections(data)}
		`);
	}
}

function cint(v) {
	return parseInt(v, 10) || 0;
}

function flt(v) {
	const n = Number(v);
	return Number.isNaN(n) ? 0 : n;
}
