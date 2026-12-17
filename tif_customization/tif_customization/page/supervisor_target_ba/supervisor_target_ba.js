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
					.stb-root{padding:12px 12px 28px;max-width:1280px;margin:0 auto}
					.stb-filters{background:#f8fafc;border:1px solid #e5e7eb;border-radius:10px;padding:12px 14px;margin-bottom:14px}
					.stb-note{font-size:12px;color:#64748b;margin:8px 0 12px;line-height:1.45}
					.stb-table-wrap{overflow:auto;margin-bottom:14px}
					.stb-table{border-collapse:collapse;width:100%;font-size:12px;background:#fff}
					.stb-table th,.stb-table td{border:1px solid #000;padding:5px 6px;vertical-align:middle;text-align:center}
					.stb-table .left{text-align:left}
					.stb-table thead th{background:#e8eef7;font-weight:700}
					.stb-sheet-wrap{overflow:auto;margin-bottom:14px}
					.stb-sheet{border-collapse:collapse;width:100%;min-width:980px;font-size:12px;font-family:Calibri,Arial,sans-serif;background:#fff}
					.stb-sheet th,.stb-sheet td{border:1px solid #000;padding:5px 6px;vertical-align:middle;text-align:center}
					.stb-sheet .left{text-align:left}
					.stb-sheet .hdr-title{background:#b4c6e7;font-weight:700;font-size:16px;padding:8px}
					.stb-sheet .hdr-sub{background:#b4c6e7;font-weight:700;font-size:14px}
					.stb-sheet .col-hdr{background:#e8eef7;font-weight:700;font-size:11px}
					.stb-sheet .actual{background:#ecfdf5;font-weight:700}
					.stb-sheet .sum td{font-weight:700;background:#f5f5f5}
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

	render_sheet(data) {
		const rows = (data.rows || [])
			.map((r) => {
				const y = r.yearly || {};
				const m = r.monthly || {};
				const scored = Boolean(r.yearly);
				return `<tr>
					<td class="left">${this.esc(r.particulars)}</td>
					<td class="left">${this.esc(this.task_category(r))}</td>
					<td class="left">${this.esc(r.explanation || "-")}</td>
					<td>${scored ? this.dash(m.target) : "-"}</td>
					<td>${scored && y.actual != null ? `<span class="actual">${this.fmt(y.actual)}</span>` : "-"}</td>
					<td>${scored ? this.dash(y.target) : "-"}</td>
					<td>${scored ? this.fmt_pct(m.percent) : "-"}</td>
				</tr>`;
			})
			.join("");

		return `
			<div class="stb-sheet-wrap">
				<table class="stb-sheet">
					<tr><th colspan="7" class="hdr-title">${this.esc(data.foundation_title || __("The ILM Foundation"))}</th></tr>
					<tr><th colspan="7" class="hdr-sub">${this.esc(data.sheet_title || __("Supervisors Target Base - KPIs"))}</th></tr>
					<tr>
						<th class="col-hdr left">${__("Particulars")}</th>
						<th class="col-hdr left">${__("Task Category")}</th>
						<th class="col-hdr">${__("Explanation")}</th>
						<th class="col-hdr">${__("Monthly Target")}</th>
						<th class="col-hdr">${__("Actual Activities")}</th>
						<th class="col-hdr">${__("Yearly Compulsory Target")}</th>
						<th class="col-hdr">${__("Percentage")}</th>
					</tr>
					<tr>
						<td class="left">${__("Per Day Points to be achieved by each Supervisor")}</td>
						<td>-</td>
						<td>${this.fmt(data.per_day_points, 2)}</td>
						<td>-</td>
						<td class="actual">${this.fmt(data.activity_actual, 2)}</td>
						<td>-</td>
						<td class="stb-green">${this.fmt_pct(data.activity_pct)}</td>
					</tr>
					${rows}
					<tr class="sum">
						<td class="left">${__("No of Working Days")}</td>
						<td colspan="5"></td>
						<td>${this.fmt(data.working_days)}</td>
					</tr>
					<tr class="sum">
						<td class="left">${__("Per day Target Points")}</td>
						<td colspan="5"></td>
						<td>${this.fmt(data.per_day_points, 2)}</td>
					</tr>
					<tr class="sum">
						<td class="left">${__("Total Expected Targets Points Monthly ***")}</td>
						<td colspan="5"></td>
						<td>${this.fmt(data.activity_target, 2)}</td>
					</tr>
					<tr class="sum">
						<td class="left">${__("Total Achieve Points Monthly")}</td>
						<td colspan="5"></td>
						<td class="stb-green">${this.fmt(data.activity_actual, 2)}</td>
					</tr>
					<tr class="sum">
						<td class="left">${__("Percentage")}</td>
						<td colspan="5"></td>
						<td class="stb-green">${this.fmt_pct(data.activity_pct)}</td>
					</tr>
					<tr class="sum">
						<td class="left">${__("Outcome %")}</td>
						<td colspan="5"></td>
						<td>${this.fmt_pct(data.outcome_pct)}</td>
					</tr>
					<tr class="sum">
						<td class="left">${__("Overall %")}</td>
						<td colspan="5">${__("70% activity + 30% outcome")}</td>
						<td class="stb-green">${this.fmt_pct(data.overall_pct)}</td>
					</tr>
				</table>
			</div>
			<p class="stb-note">
				${__("*** Total expected targets points depends on total no of working days.")}
				${__("Actual Activities are the yearly count from From Date to To Date. Percentage is the monthly achievement.")}
			</p>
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
			.map((r) => `<th>${this.esc(r.label)}</th>`)
			.concat(`<th>${__("Achieved")}</th>`)
			.join("");
		const cells = scale
			.map((r) => {
				const cls = (r.label || "").toLowerCase() === current ? "stb-tier" : "";
				return `<td class="${cls}">${this.esc(r.increment)}</td>`;
			})
			.concat(`<td class="stb-green">${this.esc(data.increment_achieved || "")}</td>`)
			.join("");
		return `<table class="stb-table">
			<thead><tr>${heads}</tr></thead>
			<tbody>
				<tr>${cells}</tr>
				<tr>
					<td class="left" colspan="${scale.length + 1}">
						${__("Current Overall")}: <strong>${this.fmt_pct(data.overall_pct)}</strong>
						— ${__("band")}: <strong>${this.esc((data.increment_tier || {}).label || "")}</strong>
					</td>
				</tr>
			</tbody>
		</table>`;
	}

	render_monthly_sections(data) {
		return `
			<div class="stb-bottom">
				<div>
					<div class="stb-title">${__("Monthly performance")} (${this.esc(data.fiscal_year_label || "")})</div>
					<div class="stb-table-wrap">
						<table class="stb-table">
							<thead>
								<tr>
									<th class="left">${__("Month")}</th>
									<th>${__("Monthly Score")}</th>
									<th>${__("Percentage")}</th>
								</tr>
							</thead>
							<tbody>
								${this.render_month_rows(data)}
								<tr>
									<td class="left"><strong>${__("Total")}</strong></td>
									<td class="stb-green">${this.fmt(data.ytd_activity_actual, 2)}</td>
									<td class="stb-green">${this.fmt_pct(data.ytd_activity_pct)}</td>
								</tr>
								<tr>
									<td class="left stb-green" colspan="2"><strong>${__("Yearly Target Score")}</strong></td>
									<td class="stb-green">${this.fmt(data.yearly_target_score, 2)}</td>
								</tr>
								<tr>
									<td class="left stb-green" colspan="2"><strong>${__("Achievement %")}</strong> (${__(
										"Overall 70/30"
									)})</td>
									<td class="stb-green">${this.fmt_pct(data.overall_pct)}</td>
								</tr>
							</tbody>
						</table>
					</div>
				</div>
				<div>
					<div class="stb-title">${__("Annual Increment (Performance base)")}</div>
					<div class="stb-table-wrap">
						${this.render_increment_table(data)}
					</div>
					<p class="stb-note"><strong>${this.esc(data.reward_note || "")}</strong></p>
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
		const notes = (data.notes || []).map((n) => `<li>${this.esc(n)}</li>`).join("");
		this.body.find(".stb-body").html(`
			<div class="stb-title">${this.esc(data.supervisor_label || __("All Supervisors"))} — ${this.esc(
				data.sheet_title || ""
			)}</div>
			<p class="stb-meta">
				${__("Period")}: <strong>${this.esc(data.from_date)} — ${this.esc(data.to_date)}</strong>
				&nbsp;|&nbsp; ${__("Outcomes YTD")}: <strong>${this.esc(data.ytd_from || data.from_date)} — ${this.esc(
					data.to_date
				)}</strong>
				&nbsp;|&nbsp; ${__("FY")}: <strong>${this.esc(data.fiscal_year_label || "")}</strong>
				&nbsp;|&nbsp; ${__("Month")}: <strong>${this.esc(data.month_label || "")}</strong>
			</p>
			${this.render_sheet(data)}
			${this.render_monthly_sections(data)}
			<table class="stb-sign">
				<tr><td class="lbl">${__("Supervisor Name")}</td><td class="box">${
					data.supervisor ? this.esc(data.supervisor_label || "") : ""
				}</td></tr>
				<tr><td class="lbl">${__("Supervisor Signature")}</td><td class="box"></td></tr>
				<tr><td class="lbl">${__("Line Manager Signature")}</td><td class="box"></td></tr>
			</table>
			${this.render_field_staff(data)}
			<ul class="stb-footnote">${notes}</ul>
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
