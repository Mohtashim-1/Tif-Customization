// Bundled so this page and its drill-down helpers always come from the same release.
{% include "tif_customization/public/js/field_visit_drilldown.js" %}

frappe.pages["sme-summary-report"].on_page_load = function (wrapper) {
	// Load the copy bundled with this page. /assets files stay cached in browsers until the next bench build.
	frappe.assets.eval_assets("/assets/tif_customization/js/field_visit_drilldown.js", "");
	Promise.resolve().then(() => {
		const page = frappe.ui.make_app_page({
			parent: wrapper,
			title: __("SME and Supervisor Report"),
			single_column: true,
		});
		new frappe.tif_customization.SMESummaryReport(page).make();
	});
};

frappe.tif_customization = frappe.tif_customization || {};

frappe.tif_customization.SMESummaryReport = class SMESummaryReport {
	constructor(page) {
		this.page = page;
		this.data = null;
	}

	make() {
		this.make_layout();
		this.make_filters();
		this.page.set_primary_action(__("Refresh"), () => this.load_data(), "refresh");
		this.page.add_action_item(__("Export CSV"), () => this.export_csv());
		this.page.add_action_item(__("Print"), () => window.print());
		this.bind_interactions();
		this.load_data();
	}

	make_layout() {
		$(this.page.body).html(`
			<div class="sme-sum" style="padding:16px;">
				<style>
					.sme-sum-note{font-size:12px;color:var(--text-muted,#6b7280);margin:0 0 12px}
					.sme-sum-table-wrap{
						overflow:auto;
						overflow-anchor:none;
						max-height:min(72vh,calc(100vh - 240px));
						border:1px solid var(--border-color,#e5e7eb);
						border-radius:8px;
						background:#fff;
						position:relative;
					}
					/* collapse breaks position:sticky on th in Chrome — scroll inside .sme-sum-table-wrap */
					.sme-sum-table{width:100%;border-collapse:separate;border-spacing:0;font-size:12px;min-width:1880px}
					.sme-sum-table th,.sme-sum-table td{padding:7px 8px;border:1px solid var(--border-color,#e5e7eb);vertical-align:middle}
					.sme-sum-table thead th{
						position:sticky;
						background:#f3f4f6;
						text-align:center;
						font-weight:600;
						white-space:nowrap;
						box-shadow:0 1px 0 #e5e7eb;
					}
					.sme-sum-table thead tr:first-child th{top:0;z-index:5}
					.sme-sum-table thead tr:nth-child(2) th{top:var(--sme-sum-thead-row1,38px);z-index:4}
					.sme-sum-table thead tr:first-child th[rowspan="2"]{z-index:6}
					.sme-sum-table thead tr:first-child th.group,
					.sme-sum-table thead tr:first-child th.kpi-group{background:#e5e7eb}
					.sme-sum-table thead tr:nth-child(2) th.me-col{background:#f5f3ff}
					.sme-sum-table .group{background:#e5e7eb}
					.sme-sum-table .kpi-group{background:#dbeafe}
					.sme-sum-table .left{text-align:left}
					.sme-sum-table .num{text-align:right;font-variant-numeric:tabular-nums}
					.sme-sum-table .sme-click{cursor:pointer;color:#0f766e;text-decoration:underline}
					.sme-sum-table .sme-click:hover{background:#ecfdf5}
					.sme-sum-break{background:#f8fafc;border:1px dashed #94a3b8;border-radius:8px;padding:10px 12px;margin:0 0 12px;font-size:13px;text-align:left}
					.sme-sum-table tfoot th{background:#f9fafb;font-weight:700}
					.sme-sum-table .sme-low{background:#fef2f2}
					.sme-sum-table .sme-low td,
					.sme-sum-table .sme-low .kpi-col{background:#fef2f2}
					.sme-sum-table .sme-low .sme-click:hover{background:#fecaca}
					.sme-sum-table .sme-low .score-col,
					.sme-sum-table .sme-low .pts-col{background:#fee2e2;font-weight:700;color:#991b1b}
					.sme-sum-table .kpi-col{background:#f8fafc}
					.sme-sum-table .me-col{background:#f5f3ff;font-weight:600;color:#5b21b6}
					.sme-sum-table .me-col.sme-click{color:#6d28d9}
					.sme-sum-table .me-col.sme-click:hover{background:#ede9fe}
					.sme-sum-title{text-align:center;font-size:18px;font-weight:700;margin:8px 0 14px}
					.sme-sum-meta{text-align:center;font-size:12px;color:#6b7280;margin-bottom:12px}
					.sme-sum-kpi-groups{display:flex;flex-direction:column;gap:12px;margin:0 0 14px}
					.sme-sum-kpi-group__title{font-size:12px;font-weight:700;color:#475569;margin:0 0 8px;text-transform:uppercase;letter-spacing:.04em}
					.sme-sum-kpis{display:grid;grid-template-columns:repeat(auto-fill,minmax(132px,150px));gap:10px;justify-content:start}
					.sme-sum-kpi{border:1px solid var(--border-color,#e5e7eb);border-top:4px solid #64748b;border-radius:10px;background:#fff;padding:12px 14px;box-shadow:0 2px 8px rgba(15,23,42,.05);max-width:150px;min-width:132px}
					.sme-sum-kpi[data-visit-metric],.sme-sum-kpi[data-points-kind],.sme-sum-kpi[data-card-kind]{cursor:pointer}
					.sme-sum-kpi[data-visit-metric]:hover,.sme-sum-kpi[data-points-kind]:hover,.sme-sum-kpi[data-card-kind]:hover{box-shadow:0 4px 14px rgba(15,23,42,.12)}
					.sme-sum-kpi__label{color:#64748b;font-size:11px;margin-bottom:6px;line-height:1.25}
					.sme-sum-kpi__value{color:#0f172a;font-size:22px;font-weight:700;line-height:1.1;font-variant-numeric:tabular-nums}
					.sme-sum-kpi__hint{margin-top:6px;font-size:10px;color:#94a3b8}
					.sme-sum-kpi--followup,.sme-sum-kpi--new,.sme-sum-kpi--marketing{border-top-color:#0d9488}
					.sme-sum-kpi--meeting{border-top-color:#ca8a04}
					.sme-sum-kpi--active,.sme-sum-kpi--inactive,.sme-sum-kpi--me{border-top-color:#7c3aed}
					.sme-sum-kpi--schools,.sme-sum-kpi--participants,.sme-sum-kpi--training{border-top-color:#ea580c}
					.sme-sum-kpi--expenses{border-top-color:#b45309}
					.sme-sum-kpi--visited{border-top-color:#2563eb}
					.sme-sum-kpi--visits,.sme-sum-kpi--half_day,.sme-sum-kpi--full_day{border-top-color:#1d4ed8}
					.sme-sum-kpi--ulama{border-top-color:#0891b2}
					.sme-sum-kpi--teachers{border-top-color:#0284c7}
					.sme-sum-kpi--headoffice{border-top-color:#6366f1}
					.sme-sum-kpi--academic{border-top-color:#64748b}
					.sme-sum-kpi--co_curricular{border-top-color:#9333ea}
					.sme-sum-kpi--grand{border-top-color:#334155}
					.sme-sum-kpi--school{border-top-color:#0f766e}
					.sme-sum-kpi--points{border-top-color:#2563eb}
					.sme-sum-kpi--earned{border-top-color:#0f766e}
					.sme-sum-kpi--pct{border-top-color:#059669}
					.sme-sum-kpi--sme{border-top-color:#475569}
					.sme-sum-kpi--supervisor{border-top-color:#7c2d12}
					@media print{
						@page{size:A4 landscape;margin:8mm}
						html,body{width:100%!important;height:auto!important;overflow:visible!important;background:#fff!important}
						.navbar,.page-head,.layout-side-section,.layout-side-section,.desk-sidebar,.page-actions,.page-form-actions,.sme-sum-filters,.sme-sum-note,.sme-sum-break,.no-print{display:none!important}
						.layout-main,.layout-main-section-wrapper,.layout-main-section,.page-content,.page-container,.container,.sme-sum{padding:0!important;margin:0!important;max-width:none!important;width:100%!important;overflow:visible!important}
						.sme-sum-kpi__hint{display:none}
						.sme-sum-kpi{box-shadow:none;break-inside:avoid}
						.sme-sum-table-wrap{overflow:visible!important;border:none;border-radius:0}
						.sme-sum-table{width:100%!important;min-width:0!important;font-size:8px;table-layout:fixed}
						.sme-sum-table th,.sme-sum-table td{padding:4px 5px;word-wrap:break-word;overflow-wrap:anywhere}
						.sme-sum-table .sme-click{color:#0f172a!important;text-decoration:none!important}
						.sme-sum-title{font-size:14px;margin:0 0 6px}
						.sme-sum-meta{font-size:9px;margin-bottom:6px}
						.sme-sum-table .sme-low td{background:#fef2f2!important;-webkit-print-color-adjust:exact;print-color-adjust:exact}
						.sme-sum-kpi-groups,.sme-sum-table-wrap{break-inside:avoid-page}
					}
				</style>
				<p class="sme-sum-note">
					Period summary for School Marketing Executives.
					Use <strong>Visit From / To Date</strong> to filter by the visit date on each Field Visit
					(Marketing / M&amp;E / Meeting / Training dates — not document creation date).
					<strong>Total Visits</strong> counts every <strong>Submitted</strong> Field Visit
					(Marketing, Meetings, M&amp;E, Training, Academic / Other).
					Draft and Cancelled documents are not included.
					Click any visit number to see the Field Visit documents behind it.
					<strong>Total Points</strong> = working days × daily target for that SME’s Type / Division
					(Karachi 6, Urban / Punjab 5, Rural 4).
					<strong>Total Earned Points</strong> = KPI points from Target Base.
					<strong>Activity %</strong> = earned ÷ total points.
					<strong>Overall %</strong> = 70% activity + 30% outcome, same as SME KPI Details.
					<strong>KPI Activities</strong> are the Target Base counts that make up earned points
					(visits, workshops, Ulama meetings, academic, etc.). Workshops, meetings and official tasks are not also scored as visits.
					Workshop score uses session count, not participant heads.
					<strong>Expenses</strong> are recorded Field Visit travel cost plus submitted Expense Claims only.
					If KM / travel cost was not entered, that visit adds Rs 0 — nothing is estimated.
				</p>
				<div id="sme-sum-filters" class="sme-sum-filters row" style="margin-bottom:12px;"></div>
				<div id="sme-sum-body"></div>
			</div>
		`);
	}

	get_current_month_range() {
		const today = frappe.datetime.get_today();
		return {
			from_date: frappe.datetime.month_start(today),
			to_date: today,
		};
	}

	make_filters() {
		const { from_date, to_date } = this.get_current_month_range();

		this.from_date = this.make_filter({
			label: __("Visit From Date"),
			fieldtype: "Date",
			fieldname: "from_date",
			reqd: 1,
			default: from_date,
		});
		this.to_date = this.make_filter({
			label: __("Visit To Date"),
			fieldtype: "Date",
			fieldname: "to_date",
			reqd: 1,
			default: to_date,
		});
		this.working_days = this.make_filter({
			label: __("Working Days"),
			fieldtype: "Int",
			fieldname: "working_days",
			description: __("Leave blank to use working days in the selected dates"),
		});
		this.region = this.make_filter({
			label: __("Fallback Region"),
			fieldtype: "Select",
			fieldname: "region",
			description: __("Used only if the SME has no Field Officer Type / Division"),
			options: [
				"",
				"karachi",
				"punjab",
				"urban",
				"rural",
			].join("\n"),
			default: "karachi",
		});
		// Friendly labels via change after render
		setTimeout(() => {
			const $sel = $(this.region.$input);
			$sel.find('option[value="karachi"]').text(__("Karachi"));
			$sel.find('option[value="punjab"]').text(__("Punjab"));
			$sel.find('option[value="urban"]').text(__("Other Province Urban"));
			$sel.find('option[value="rural"]').text(__("Other Province Rural"));
		}, 0);

		this.supervisor = this.make_filter({
			label: __("Supervisor"),
			fieldtype: "Autocomplete",
			fieldname: "supervisor",
			options: [],
			description: __("Filter by Field Supervisor on Field Officer (line manager, not HR Reports To)"),
			change: () => {
				this.employee.set_value("");
				this.schedule_load();
			},
		});
		this.setup_supervisor_autocomplete();

		this.employee = this.make_filter({
			label: __("SME"),
			fieldtype: "Link",
			fieldname: "employee",
			options: "Employee",
			get_query: () => {
				const supervisor = (this.supervisor.get_value() || "").trim();
				if (supervisor) {
					return {
						query:
							"tif_customization.tif_customization.page.sme_summary_report.sme_summary_report.get_sme_employee_query",
						filters: { supervisor },
					};
				}
				return {
					filters: {
						status: "Active",
						designation: "School Marketing Executive",
					},
				};
			},
		});
	}

	setup_supervisor_autocomplete() {
		this.supervisor.df.get_query = () => ({
			query:
				"tif_customization.tif_customization.page.supervisor_target_ba.supervisor_target_ba.get_supervisor_options",
		});
		this.supervisor.refresh();
	}

	update_supervisor_hint(data) {
		const stats = (data && data.supervisor_stats) || {};
		const total = stats.total || 0;
		const smeSup = stats.sme_supervisors || 0;
		const officers = stats.total_field_officers || 0;
		const desc =
			total > 0
				? __("Field supervisors: {0} · {1} field officers report to them ({2} with SMEs)", [
						total,
						officers,
						smeSup,
					])
				: __("No field supervisors found. Set Field Supervisor on each Field Officer record.");
		this.supervisor.df.description = desc;
		this.supervisor.refresh();
	}

	make_filter(df) {
		const wrap = $('<div class="col-md-2" style="margin-bottom:8px;"></div>');
		$("#sme-sum-filters").append(wrap);
		const control = frappe.ui.form.make_control({
			parent: wrap,
			df: Object.assign({ change: () => this.schedule_load() }, df),
			render_input: true,
		});
		control.refresh();
		if (df.default !== undefined && df.default !== null && df.default !== "") {
			control.set_value(df.default);
		}
		return control;
	}

	schedule_load() {
		clearTimeout(this._timer);
		this._timer = setTimeout(() => this.load_data(), 350);
	}

	get_drilldown_staff() {
		const empId = this.employee.get_value() || "";
		if (!empId) return "";
		const rows = (this.data && this.data.rows) || [];
		const row = rows.find((r) => r.employee === empId);
		if (row) return row.employee_name || row.user_id || empId;
		return empId;
	}

	get_filters() {
		const month = this.get_current_month_range();
		const employee = this.employee.get_value() || "";
		return {
			from_date: this.from_date.get_value() || month.from_date,
			to_date: this.to_date.get_value() || month.to_date,
			working_days: this.working_days.get_value() || "",
			region: this.region.get_value() || "karachi",
			supervisor: (this.supervisor.get_value() || "").trim(),
			employee,
			staff: this.get_drilldown_staff() || employee,
			submitted_only: 1,
			sme_kpi_metrics: 1,
		};
	}

	load_data() {
		const filters = this.get_filters();
		if (!filters.from_date || !filters.to_date) {
			frappe.msgprint(__("Please select Visit From Date and Visit To Date."));
			return;
		}
		$("#sme-sum-body").html(`<p class="text-muted">${__("Loading...")}</p>`);
		frappe.call({
			method:
				"tif_customization.tif_customization.page.sme_summary_report.sme_summary_report.get_report_data",
			args: { filters },
			callback: (r) => {
				if (!r.message) {
					$("#sme-sum-body").html(`<p class="text-danger">${__("Failed to load.")}</p>`);
					return;
				}
				this.data = r.message;
				this.update_supervisor_hint(r.message);
				this.render(r.message);
			},
			error: () => {
				$("#sme-sum-body").html(`<p class="text-danger">${__("Failed to load.")}</p>`);
			},
		});
	}

	fmt(n) {
		return frappe.format(n || 0, { fieldtype: "Int" });
	}

	fmt_cur(n) {
		return frappe.format(n || 0, { fieldtype: "Currency" });
	}

	fmt_score(n) {
		return frappe.format(flt(n || 0), { fieldtype: "Float", precision: 2 });
	}

	fmt_pct(n) {
		return `${this.fmt_score(n)}%`;
	}

	me_visits(row) {
		if (!row) return 0;
		if (row.me != null && row.me !== "") return row.me;
		return cint(row.active) + cint(row.inactive);
	}

	click_td(n, metric, staff, extraClass = "") {
		const staffAttr = staff ? ` data-visit-staff="${frappe.utils.escape_html(staff)}"` : "";
		const cls = extraClass ? ` ${extraClass}` : "";
		return `<td class="num sme-click${cls}" data-visit-metric="${metric}"${staffAttr} title="${__("Click to see Field Visits")}">${this.fmt(n)}</td>`;
	}

	points_td(value, kind, row, html) {
		const emp = (row && (row.employee || row.employee_name || row.user_id)) || "";
		const extra = kind === "pct" ? "score-col" : "pts-col";
		return `<td class="num sme-click ${extra}" data-points-kind="${kind}" data-employee="${frappe.utils.escape_html(
			emp
		)}" title="${__("Click to see how this is calculated")}">${html}</td>`;
	}

	kpi_columns_without_visits(data) {
		return this.kpi_columns(data).filter((c) => c.key !== "visits");
	}

	max_visited_days(data) {
		let max = 0;
		for (const r of (data && data.rows) || []) {
			max = Math.max(max, cint(r.visited_days) || 0);
		}
		return max;
	}

	kpi_columns(data) {
		return (
			(data && data.kpi_columns) || [
				{ key: "visits", label: __("Total Visits"), metric: "visits" },
				{ key: "half_day_workshop", label: __("Half Day WS"), metric: "half_day_workshop" },
				{ key: "full_day_session", label: __("Full Day Session"), metric: "full_day_session" },
				{ key: "meeting_ulama", label: __("Ulama / Educationist"), metric: "meeting_ulama" },
				{ key: "teachers_training_meeting", label: __("Teachers Training"), metric: "teachers_training_meeting" },
				{ key: "headoffice_visit", label: __("Head / Regional Office"), metric: "headoffice_visit" },
				{ key: "academic_task", label: __("Academic"), metric: "academic_task" },
				{ key: "co_curricular", label: __("Co-curricular"), metric: "co_curricular" },
			]
		);
	}

	kpi_card_groups(data) {
		const k = data.kpis || {};
		const expenseTotal = flt((data.totals || {}).expenses ?? k.expenses ?? 0);
		const visitedDaysMax = this.max_visited_days(data);
		return [
			{
				title: __("Marketing & M&E"),
				cards: [
					{ label: __("Followup & Other Visits"), value: this.fmt(k.followup), style: "followup", metric: "followup" },
					{ label: __("New"), value: this.fmt(k.new), style: "new", metric: "new" },
					{ label: __("Meetings"), value: this.fmt(k.meetings), style: "meeting", metric: "meeting" },
					{ label: __("M&E Visits"), value: this.fmt(k.me), style: "me", metric: "me" },
					{ label: __("M&E Active"), value: this.fmt(k.active), style: "active", metric: "me_active" },
					{ label: __("M&E Inactive"), value: this.fmt(k.inactive), style: "inactive", metric: "me_inactive" },
					{
						label: __("Grand Total"),
						value: this.fmt(k.grand_total),
						style: "grand",
						metric: "grand_total",
					},
					{
						label: __("School Visits"),
						value: this.fmt(k.school_visits),
						style: "school",
						metric: "school_visits",
					},
				],
			},
			{
				title: __("Training & Expenses"),
				cards: [
					{ label: __("Schools Attended"), value: this.fmt(k.schools), style: "schools", metric: "schools" },
					{ label: __("Participants"), value: this.fmt(k.participants), style: "participants", metric: "participants" },
					{
						label: __("Expenses"),
						value: this.fmt_cur(expenseTotal),
						style: "expenses",
						cardKind: "expenses",
						hint: __("Recorded Field Visit travel cost plus Expense Claims. Blank KM is not estimated."),
					},
					{
						label: __("Visited Days"),
						value: this.fmt(visitedDaysMax),
						style: "visited",
						metric: "visited_days",
						hint: __("Highest value in the table Visited Days column"),
					},
				],
			},
			{
				title: __("KPI Activities"),
				cards: [
					{ label: __("Total Visits"), value: this.fmt(k.visits), style: "visits", metric: "visits" },
					{
						label: __("Half Day WS"),
						value: this.fmt(k.half_day_workshop),
						style: "half_day",
						metric: "half_day_workshop",
					},
					{
						label: __("Full Day Session"),
						value: this.fmt(k.full_day_session),
						style: "full_day",
						metric: "full_day_session",
					},
					{
						label: __("Ulama / Educationist"),
						value: this.fmt(k.meeting_ulama),
						style: "ulama",
						metric: "meeting_ulama",
					},
					{
						label: __("Teachers Training"),
						value: this.fmt(k.teachers_training_meeting),
						style: "teachers",
						metric: "teachers_training_meeting",
					},
					{
						label: __("Head / Regional Office"),
						value: this.fmt(k.headoffice_visit),
						style: "headoffice",
						metric: "headoffice_visit",
					},
					{ label: __("Academic"), value: this.fmt(k.academic_task), style: "academic", metric: "academic_task" },
					{
						label: __("Co-curricular"),
						value: this.fmt(k.co_curricular),
						style: "co_curricular",
						metric: "co_curricular",
					},
				],
			},
			{
				title: __("Score"),
				cards: [
					{
						label: __("Field Supervisors"),
						value: this.fmt(k.supervisor_count),
						style: "supervisor",
						cardKind: "supervisor_list",
						hint: __("Field Officers who manage other Field Officers"),
					},
				],
			},
		];
	}

	render_kpi_card(card) {
		const attrs = [];
		if (card.metric) attrs.push(`data-visit-metric="${frappe.utils.escape_html(card.metric)}"`);
		if (card.pointsKind) attrs.push(`data-points-kind="${frappe.utils.escape_html(card.pointsKind)}"`);
		if (card.cardKind) attrs.push(`data-card-kind="${frappe.utils.escape_html(card.cardKind)}"`);
		const clickable = card.metric || card.pointsKind || card.cardKind;
		const hint = card.hint || (clickable ? __("Click to see details") : __("Period total"));
		return `
			<div class="sme-sum-kpi sme-sum-kpi--${card.style}" ${attrs.join(" ")} title="${clickable ? __("Click to see details") : ""}">
				<div class="sme-sum-kpi__label">${card.label}</div>
				<div class="sme-sum-kpi__value">${card.value}</div>
				<div class="sme-sum-kpi__hint">${hint}</div>
			</div>`;
	}

	render_kpi_cards(data) {
		const groups = this.kpi_card_groups(data);
		return `<div class="sme-sum-kpi-groups">${groups
			.map(
				(group) => `
			<div class="sme-sum-kpi-group">
				<div class="sme-sum-kpi-group__title">${group.title}</div>
				<div class="sme-sum-kpis">${group.cards.map((c) => this.render_kpi_card(c)).join("")}</div>
			</div>`
			)
			.join("")}</div>`;
	}

	render(data) {
		const fromLabel = frappe.datetime.str_to_user(data.from_date);
		const toLabel = frappe.datetime.str_to_user(data.to_date);
		const rows = [...(data.rows || [])].sort(
			(a, b) => flt(b.percentage) - flt(a.percentage) || String(a.employee_name || "").localeCompare(String(b.employee_name || "")),
		);
		const t = data.totals || {};
		const kpiCols = this.kpi_columns(data);
		const kpiColsMain = this.kpi_columns_without_visits(data);
		const colCount = 16 + kpiCols.length;

		const kpi_tds = (src, staff, cols) =>
			(cols || kpiColsMain)
				.map((c) => this.click_td(src[c.key], c.metric || c.key, staff))
				.join("");

		const tail_tds = (src, staff) => `
					<td class="num">${this.fmt_cur(src.expenses)}</td>
					${this.click_td(src.visited_days, "visited_days", staff)}
					${this.click_td(src.visits, "visits", staff)}`;

		const body = rows.length
			? rows
					.map((r) => {
						const staff = r.employee_name || r.user_id || "";
						const low = flt(r.percentage) < 50;
						return `
				<tr class="${low ? "sme-low" : ""}">
					<td class="left">${frappe.utils.escape_html(r.label || "")}</td>
					<td>${frappe.utils.escape_html(r.division || r.region_label || "—")}</td>
					${this.click_td(r.followup, "followup", staff)}
					${this.click_td(r.new, "new", staff)}
					${this.click_td(r.meetings, "meeting", staff)}
					${this.click_td(this.me_visits(r), "me", staff, "me-col")}
					${this.click_td(r.schools, "schools", staff)}
					${this.click_td(r.participants, "participants", staff)}
					${kpi_tds(r, staff)}
					${tail_tds(r, staff)}
					${this.kpi_cells(r)}
				</tr>`;
					})
					.join("")
			: `<tr><td colspan="${colCount}" class="text-center text-muted">${__("No SMEs found")}</td></tr>`;

		$("#sme-sum-body").html(`
			<div class="sme-sum-title">${__("Summary")} (${__("Visit Date")}: ${fromLabel} ${__("to")} ${toLabel})</div>
			${this.render_kpi_cards(data)}
			<div class="sme-sum-break">
				<strong>${__("Visit numbers are clickable.")}</strong>
				${__("Total Visits")} = ${__("every Submitted Field Visit")} (${__("Marketing, Meetings, M&E, Training, Academic / Other")}).
				${__("Draft and Cancelled are excluded.")}.
				${__("KPI Activities")} = ${__("Target Base counts that earn points")}. ${__("Earned points score each workshop, meeting and official task once, so they are left out of the scored Visits count")}.
				${__("Click a visit number to open Field Visits. Click Total Points / Earned Points / Overall % to see the Target Base breakdown.")}
			</div>
			<div class="sme-sum-meta">
				${__("Visit Date")}: <strong>${fromLabel} – ${toLabel}</strong>
				&nbsp;|&nbsp;
				${__("Working Days")}: <strong>${data.working_days}</strong>
				${
					data.supervisor_label
						? `&nbsp;|&nbsp; ${__("Supervisor")}: <strong>${frappe.utils.escape_html(data.supervisor_label)}</strong>`
						: ""
				}
				&nbsp;|&nbsp;
				${__("Daily points by Type / Division")}:
				<strong>${__("Karachi")} 6</strong>,
				<strong>${__("Urban / Punjab")} 5</strong>,
				<strong>${__("Rural")} 4</strong>
				${__("× working days")}
			</div>
			<p class="text-muted small" style="margin:0 0 6px;">${__(
				"Scroll inside the table box below — column headers stay fixed while you move through rows."
			)}</p>
			<div class="sme-sum-table-wrap">
				<table class="sme-sum-table">
					<thead>
						<tr>
							<th rowspan="2" class="left">${__("Name")}</th>
							<th rowspan="2">${__("Type / Division")}</th>
							<th colspan="2" class="group">${__("Marketing Visits")}</th>
							<th colspan="1" class="group">${__("Meetings")}</th>
							<th colspan="1" class="group">${__("M&E Visits")}</th>
							<th colspan="2" class="group">${__("Training Sessions")}</th>
							<th colspan="${kpiColsMain.length}" class="kpi-group">${__("KPI Activities")}</th>
							<th colspan="3" class="group">${__("Totals")}</th>
							<th colspan="6" class="group">${__("KPI Points")}</th>
						</tr>
						<tr>
							<th>${__("Followup & Other Visits")}</th>
							<th>${__("New")}</th>
							<th>${__("Meetings")}</th>
							<th class="me-col">${__("M&E Visits")}</th>
							<th>${__("No. of Schools Attended")}</th>
							<th>${__("No. of participants")}</th>
							${kpiColsMain.map((c) => `<th>${__(c.label)}</th>`).join("")}
							<th>${__("Expenses")}</th>
							<th>${__("Visited Days")}</th>
							<th>${__("Total Visits")}</th>
							${this.kpi_headers(data)}
						</tr>
					</thead>
					<tbody>${body}</tbody>
					<tfoot>
						<tr>
							<th class="left">${__("Total")}</th>
							<th></th>
							${this.click_td(t.followup, "followup", "")}
							${this.click_td(t.new, "new", "")}
							${this.click_td(t.meetings, "meeting", "")}
							${this.click_td(this.me_visits(t), "me", "", "me-col")}
							${this.click_td(t.schools, "schools", "")}
							${this.click_td(t.participants, "participants", "")}
							${kpi_tds(t, "")}
							${tail_tds(t, "")}
							${this.kpi_cells(t)}
						</tr>
					</tfoot>
				</table>
			</div>
		`);
		this.bind_interactions();
		this.sync_sticky_table_header();
	}

	sync_sticky_table_header() {
		const wrap = document.querySelector(".sme-sum-table-wrap");
		if (!wrap) return;
		const row1 = wrap.querySelector("thead tr:first-child");
		if (!row1) return;
		const h = Math.ceil(row1.getBoundingClientRect().height);
		if (h > 0) {
			wrap.style.setProperty("--sme-sum-thead-row1", `${h}px`);
		}
		const resize = () => this.sync_sticky_table_header();
		if (!this._stickyHeaderResizeBound) {
			this._stickyHeaderResizeBound = true;
			$(window).on("resize.smeSumSticky", resize);
		}
	}

	bind_interactions() {
		const $root = $(".sme-sum");
		const me = this;

		$root.off("click.smeSumVisit click.smeSumPoints click.smeSumCard");

		$root.on("click.smeSumVisit", "[data-visit-metric]", function (e) {
			e.preventDefault();
			e.stopPropagation();
			const metric = $(this).attr("data-visit-metric");
			if (!metric) return;
			const staff = $(this).attr("data-visit-staff") || "";
			const ctx = me.get_filters();
			if (!ctx.from_date || !ctx.to_date) {
				frappe.msgprint(__("Please select Visit From Date and Visit To Date."));
				return;
			}
			if (!frappe.tif_customization || !frappe.tif_customization.open_visit_drilldown) {
				frappe.msgprint(__("Drill-down module is still loading. Please refresh the page."));
				return;
			}
			frappe.tif_customization.open_visit_drilldown({
				sme_kpi: frappe.tif_customization.sme_kpi_drilldown_flag(metric),
				from_date: ctx.from_date,
				to_date: ctx.to_date,
				staff: staff || ctx.staff || ctx.employee || "",
				metric,
				submitted_only: ctx.submitted_only || 1,
			});
		});

		$root.on("click.smeSumPoints", "[data-points-kind]", function (e) {
			e.preventDefault();
			e.stopPropagation();
			me.show_points_detail($(this).attr("data-points-kind") || "", $(this).attr("data-employee") || "");
		});

		$root.on("click.smeSumCard", "[data-card-kind]", function (e) {
			e.preventDefault();
			e.stopPropagation();
			const kind = $(this).attr("data-card-kind");
			if (kind === "expenses") me.show_expense_detail();
			else if (kind === "sme_count") me.show_sme_list();
			else if (kind === "supervisor_list") me.show_supervisor_list();
		});
	}

	show_supervisor_list() {
		const data = this.data || {};
		const stats = data.supervisor_stats || {};
		const rows = [...(data.supervisors || [])];
		const body = rows.length
			? rows
					.map(
						(r) => `<tr>
				<td>${frappe.utils.escape_html(r.label || r.employee_name || "")}</td>
				<td>${frappe.utils.escape_html(r.division || "—")}</td>
				<td>${frappe.utils.escape_html(r.designation || "—")}</td>
				<td class="num">${this.fmt(r.field_officer_count)}</td>
				<td class="num">${this.fmt(r.sme_count)}</td>
			</tr>`,
					)
					.join("")
			: `<tr><td colspan="5" class="text-muted text-center">${__("No field supervisors found")}</td></tr>`;

		const d = new frappe.ui.Dialog({
			title: __("Field Supervisors"),
			size: "large",
			fields: [{ fieldtype: "HTML", fieldname: "html" }],
			primary_action_label: __("Close"),
			primary_action: () => d.hide(),
		});
		d.fields_dict.html.$wrapper.html(`
			<p class="text-muted" style="font-size:12px;margin-bottom:10px;">
				${__(
					"Field supervisors are Field Officers who manage other Field Officers (Field Supervisor link on Field Officer). Example: Hammad Saleem → Field Supervisor: M. Adnan Munir."
				)}
				<br>
				${__("Supervisors")}: <strong>${this.fmt(stats.total || rows.length)}</strong>
				&nbsp;·&nbsp;
				${__("Field officers under them")}: <strong>${this.fmt(stats.total_field_officers || 0)}</strong>
				&nbsp;·&nbsp;
				${__("SMEs under them")}: <strong>${this.fmt(stats.total_smes || 0)}</strong>
			</p>
			<div class="table-responsive" style="max-height:420px;overflow:auto;">
				<table class="table table-bordered table-hover" style="font-size:12px;margin:0;">
					<thead>
						<tr>
							<th>${__("Supervisor")}</th>
							<th>${__("Type / Division")}</th>
							<th>${__("Designation")}</th>
							<th class="text-right">${__("Field Officers")}</th>
							<th class="text-right">${__("SMEs")}</th>
						</tr>
					</thead>
					<tbody>${body}</tbody>
					<tfoot>
						<tr>
							<th>${__("Total")}</th>
							<th></th>
							<th></th>
							<th class="text-right">${this.fmt(stats.total_field_officers || 0)}</th>
							<th class="text-right">${this.fmt(stats.total_smes || 0)}</th>
						</tr>
					</tfoot>
				</table>
			</div>
		`);
		d.show();
	}

	show_sme_list() {
		const data = this.data || {};
		const rows = [...(data.rows || [])].sort(
			(a, b) => flt(b.percentage) - flt(a.percentage) || String(a.employee_name || "").localeCompare(String(b.employee_name || "")),
		);
		const body = rows.length
			? rows
					.map(
						(r) => `<tr>
				<td>${frappe.utils.escape_html(r.label || r.employee_name || "")}</td>
				<td>${frappe.utils.escape_html(r.division || r.region_label || "—")}</td>
				<td class="num">${this.fmt(r.grand_total)}</td>
				<td class="num">${this.fmt_score(r.earned_points)}</td>
				<td class="num">${this.fmt_pct(r.percentage)}</td>
			</tr>`,
					)
					.join("")
			: `<tr><td colspan="5" class="text-muted text-center">${__("No SMEs found")}</td></tr>`;

		const d = new frappe.ui.Dialog({
			title: __("SMEs in Report"),
			size: "large",
			fields: [{ fieldtype: "HTML", fieldname: "html" }],
			primary_action_label: __("Close"),
			primary_action: () => d.hide(),
		});
		d.fields_dict.html.$wrapper.html(`
			<p class="text-muted" style="font-size:12px;margin-bottom:10px;">
				${__("Visit Date")}: ${frappe.utils.escape_html(frappe.datetime.str_to_user(data.from_date || ""))}
				– ${frappe.utils.escape_html(frappe.datetime.str_to_user(data.to_date || ""))}
				&nbsp;·&nbsp; ${__("Total")}: <strong>${rows.length}</strong>
			</p>
			<div class="table-responsive" style="max-height:420px;overflow:auto;">
				<table class="table table-bordered table-hover" style="font-size:12px;margin:0;">
					<thead>
						<tr>
							<th>${__("Name")}</th>
							<th>${__("Type / Division")}</th>
							<th class="text-right">${__("Grand Total")}</th>
							<th class="text-right">${__("Earned Points")}</th>
							<th class="text-right">${__("Overall %")}</th>
						</tr>
					</thead>
					<tbody>${body}</tbody>
				</table>
			</div>
		`);
		d.show();
	}

	show_expense_detail() {
		const filters = this.get_filters();
		if (!filters.from_date || !filters.to_date) {
			frappe.msgprint(__("Please select Visit From Date and Visit To Date."));
			return;
		}
		const d = new frappe.ui.Dialog({
			title: __("Expenses"),
			size: "extra-large",
			fields: [{ fieldtype: "HTML", fieldname: "html" }],
			primary_action_label: __("Close"),
			primary_action: () => d.hide(),
		});
		d.fields_dict.html.$wrapper.html(
			`<div class="text-muted" style="padding:20px;text-align:center">${__("Loading…")}</div>`,
		);
		d.show();

		frappe.call({
			method:
				"tif_customization.tif_customization.page.sme_summary_report.sme_summary_report.get_expense_drilldown",
			args: { filters },
			callback: (r) => {
				const payload = r.message || {};
				const rows = payload.rows || [];
				const body = rows.length
					? rows
							.map(
								(row) => `<tr>
						<td>${frappe.utils.escape_html(row.source || "")}</td>
						<td><a href="${frappe.utils.escape_html(row.url)}">${frappe.utils.escape_html(row.name)}</a></td>
						<td>${frappe.utils.escape_html(row.posting_date || "")}</td>
						<td>${frappe.utils.escape_html(row.employee_name || "")}</td>
						<td class="text-right">${frappe.format(row.amount || 0, { fieldtype: "Currency" })}</td>
						<td>${frappe.utils.escape_html(row.status || "")}</td>
					</tr>`,
							)
							.join("")
					: `<tr><td colspan="6" class="text-muted text-center">${__("No expenses in this period.")}</td></tr>`;

				d.fields_dict.html.$wrapper.html(`
					<div class="mb-2">
						${__("Total")}: <strong>${payload.count || 0}</strong>
						&nbsp;·&nbsp;
						${__("Amount")}: <strong>${frappe.format(payload.total || 0, { fieldtype: "Currency" })}</strong>
					</div>
					<div class="table-responsive" style="max-height:420px;overflow:auto;">
						<table class="table table-bordered table-hover" style="font-size:12px;margin:0;">
							<thead>
								<tr>
									<th>${__("Source")}</th>
									<th>${__("Reference")}</th>
									<th>${__("Date")}</th>
									<th>${__("Employee")}</th>
									<th class="text-right">${__("Amount")}</th>
									<th>${__("Status / Type")}</th>
								</tr>
							</thead>
							<tbody>${body}</tbody>
						</table>
					</div>
				`);
			},
			error: () => {
				d.fields_dict.html.$wrapper.html(
					`<p class="text-danger text-center">${__("Failed to load expenses.")}</p>`,
				);
			},
		});
	}

	fmt_plain(n, digits = 2) {
		const x = flt(n || 0);
		return x.toLocaleString(undefined, {
			minimumFractionDigits: digits,
			maximumFractionDigits: digits,
		});
	}

	show_points_detail(kind, employee) {
		const data = this.data || {};
		const emp = (employee || "").trim();
		const row = emp
			? (data.rows || []).find(
					(r) => r.employee === emp || r.employee_name === emp || r.user_id === emp
			  )
			: null;
		const src = row || data.totals || {};
		const breakdown = src.points_breakdown || (data.totals || {}).points_breakdown || [];
		const staff = row ? row.employee_name || row.user_id || "" : "";
		const workingDays = row ? row.working_days : data.working_days;
		const perDay = row ? row.per_day_points : null;
		const regionName = row
			? row.division || row.region_label || ""
			: __("all Type / Division sheets");
		const totalPts = flt(src.total_points);
		const earned = flt(src.earned_points);
		const pct = flt(src.activity_pct != null ? src.activity_pct : src.percentage);
		const overallPct = flt(src.overall_pct != null ? src.overall_pct : src.percentage);
		const title = row
			? `${__("KPI Points")} — ${row.label || row.employee_name}`
			: __("KPI Points — Grand Total");

		const sorted = [...breakdown].sort((a, b) => flt(b.earned) - flt(a.earned));
		const lines = sorted.length
			? sorted
					.map((line) => {
						const has = flt(line.earned) > 0;
						const yearlyRow = line.score_mode && line.score_mode !== "Monthly";
						const yearlyFrom = yearlyRow
							? (this.data && this.data.ytd_from) ||
							  frappe.tif_customization.sme_kpi_fiscal_start(
									(this.data && this.data.to_date) || this.get_filters().to_date,
									(this.data && this.data.from_date) || this.get_filters().from_date
							  )
							: "";
						const actualHtml = `<a href="#" class="sme-pts-link" data-sme-kpi="1" ${yearlyFrom ? `data-visit-from="${frappe.utils.escape_html(yearlyFrom)}"` : ""} data-visit-metric="${frappe.utils.escape_html(
							line.metric || line.key
						)}" data-visit-staff="${frappe.utils.escape_html(staff)}">${this.fmt_plain(
							line.actual,
							flt(line.actual) % 1 ? 2 : 0
						)}</a>`;
						const ptsEach = line.points == null ? "—" : this.fmt_plain(line.points, 0);
						const actualN = this.fmt_plain(line.actual, flt(line.actual) % 1 ? 2 : 0);
						const calc = line.points == null ? "—" : `${actualN} × ${ptsEach}`;
						return `<tr class="${has ? "sme-pts-row--hit" : "sme-pts-row--zero"}">
					<td>${frappe.utils.escape_html(line.label || line.key)}${yearlyRow ? ` <small class="text-muted">(${__("Fiscal YTD")})</small>` : ""}</td>
					<td class="sme-pts-num">${actualHtml}</td>
					<td class="sme-pts-num">${calc}</td>
					<td class="sme-pts-num sme-pts-earned">${this.fmt_plain(line.earned)}</td>
				</tr>`;
					})
					.join("")
			: `<tr><td colspan="4" class="text-muted text-center">${__("No KPI breakdown")}</td></tr>`;

		const totalHint = row
			? `${workingDays} ${__("working days")} × ${perDay} ${__("pts/day")} · ${frappe.utils.escape_html(
					regionName
			  )}${row.working_days_note ? `<br>${frappe.utils.escape_html(row.working_days_note)}` : ""}`
			: `${__("Sum of each SME’s working days × their daily target")}`;

		const d = new frappe.ui.Dialog({
			title,
			size: "extra-large",
			fields: [{ fieldtype: "HTML", fieldname: "html" }],
			primary_action_label: __("Close"),
			primary_action: () => d.hide(),
		});
		d.$wrapper.addClass("sme-pts-dialog");
		d.fields_dict.html.$wrapper.html(`
			<style>
				.sme-pts-dialog .modal-body{padding-top:12px}
				.sme-pts-wrap{font-family:inherit;color:#0f172a}
				.sme-pts-cards{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:0 0 14px}
				.sme-pts-card{border:1px solid #e2e8f0;border-radius:10px;padding:12px 14px;background:#fff}
				.sme-pts-card--target{border-top:3px solid #2563eb;background:#eff6ff}
				.sme-pts-card--earned{border-top:3px solid #0f766e;background:#ecfdf5}
				.sme-pts-card--pct{border-top:3px solid #059669;background:#f0fdf4}
				.sme-pts-card__label{font-size:11px;font-weight:600;letter-spacing:.02em;text-transform:uppercase;color:#64748b;margin-bottom:4px}
				.sme-pts-card__value{font-size:26px;font-weight:700;line-height:1.15;font-variant-numeric:tabular-nums}
				.sme-pts-card__hint{margin-top:6px;font-size:12px;color:#475569;line-height:1.35}
				.sme-pts-note{font-size:12px;color:#64748b;margin:0 0 8px}
				.sme-pts-table-wrap{border:1px solid #e2e8f0;border-radius:10px;overflow:auto;max-height:420px;background:#fff}
				.sme-pts-table{width:100%;border-collapse:separate;border-spacing:0;font-size:13px;margin:0}
				.sme-pts-table th,.sme-pts-table td{padding:8px 12px;border-bottom:1px solid #e2e8f0;vertical-align:middle}
				.sme-pts-table thead th{position:sticky;top:0;background:#f1f5f9;z-index:1;font-size:11px;text-transform:uppercase;letter-spacing:.03em;color:#334155;font-weight:700}
				.sme-pts-table tbody td:first-child{max-width:420px}
				.sme-pts-num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap;width:1%}
				.sme-pts-earned{font-weight:700}
				.sme-pts-row--hit td{background:#f0fdf4}
				.sme-pts-row--zero td{color:#94a3b8}
				.sme-pts-table tfoot th{background:#f8fafc;font-weight:700;border-bottom:0}
				.sme-pts-link{color:#0f766e;text-decoration:underline;font-weight:600}
				.sme-pts-link:hover{color:#115e59}
				@media (max-width:800px){.sme-pts-cards{grid-template-columns:1fr}}
			</style>
			<div class="sme-pts-wrap">
				<div class="sme-pts-cards">
					<div class="sme-pts-card sme-pts-card--target">
						<div class="sme-pts-card__label">${__("Total Points")}</div>
						<div class="sme-pts-card__value">${this.fmt_plain(totalPts, 0)}</div>
						<div class="sme-pts-card__hint">${totalHint}</div>
					</div>
					<div class="sme-pts-card sme-pts-card--earned">
						<div class="sme-pts-card__label">${__("Total Earned Points")}</div>
						<div class="sme-pts-card__value">${this.fmt_plain(earned, 0)}</div>
						<div class="sme-pts-card__hint">${__("Sum of actual × points for each Target Base KPI")}</div>
					</div>
					<div class="sme-pts-card sme-pts-card--pct">
						<div class="sme-pts-card__label">${__("Activity %")}</div>
						<div class="sme-pts-card__value">${this.fmt_plain(pct)}%</div>
						<div class="sme-pts-card__hint">${this.fmt_plain(earned, 0)} ÷ ${this.fmt_plain(totalPts, 0)}</div>
					</div>
					<div class="sme-pts-card sme-pts-card--pct">
						<div class="sme-pts-card__label">${__("Outcome %")}</div>
						<div class="sme-pts-card__value">${this.fmt_plain(src.outcome_pct)}%</div>
						<div class="sme-pts-card__hint">${row ? __("Average of yearly outcome targets from 1 July, each capped at 100%") : __("Average of SMEs")}</div>
					</div>
					<div class="sme-pts-card sme-pts-card--pct">
						<div class="sme-pts-card__label">${__("Overall %")}</div>
						<div class="sme-pts-card__value">${this.fmt_plain(overallPct)}%</div>
						<div class="sme-pts-card__hint">${row ? this.kpi_weight_label(data) : __("Average of SMEs with a target, excluding former staff with no points")}</div>
					</div>
				</div>
				<p class="sme-pts-note">${__("Green rows earned points. The Visits row leaves out workshops, meetings and official tasks. A teachers training session held during an M&E visit also earns training points. Click an Actual number to open those Field Visits.")}</p>
				<div class="sme-pts-table-wrap">
					<table class="sme-pts-table">
						<thead>
							<tr>
								<th>${__("KPI Activity")}</th>
								<th class="sme-pts-num">${__("Actual")}</th>
								<th class="sme-pts-num">${__("Calculation")}</th>
								<th class="sme-pts-num">${__("Earned")}</th>
							</tr>
						</thead>
						<tbody>${lines}</tbody>
						<tfoot>
							<tr>
								<th>${__("Total Earned Points")}</th>
								<th></th>
								<th></th>
								<th class="sme-pts-num">${this.fmt_plain(earned)}</th>
							</tr>
						</tfoot>
					</table>
				</div>
			</div>
		`);
		if (frappe.tif_customization && frappe.tif_customization.bind_clickable_numbers) {
			frappe.tif_customization.bind_clickable_numbers(d.$wrapper, () => this.get_filters());
		}
		d.show();
	}

	kpi_weight_label(data) {
		const w = (data && data.kpi_weights) || { activity: 70, outcome: 30 };
		return `${flt(w.activity)}% ${__("activity")} + ${flt(w.outcome)}% ${__("outcome")}`;
	}

	kpi_cells(src) {
		return [
			this.points_td(src.working_days, "total", src, this.fmt(src.working_days)),
			this.points_td(src.total_points, "total", src, this.fmt_score(src.total_points)),
			this.points_td(src.earned_points, "earned", src, this.fmt_score(src.earned_points)),
			this.points_td(src.activity_pct, "pct", src, this.fmt_pct(src.activity_pct)),
			this.points_td(src.outcome_pct, "pct", src, this.fmt_pct(src.outcome_pct)),
			this.points_td(src.percentage, "pct", src, this.fmt_pct(src.percentage)),
		].join("");
	}

	kpi_headers(data, attrs = "") {
		return [
			[__("Working Days"), __("Excludes each SME's weekly offs, holidays, approved leave and days outside employment")],
			[__("Total Points"), __("Working Days × daily target points")],
			[__("Total Earned Points"), __("Sum of actual activities × points each. Click for the breakdown")],
			[__("Activity %"), __("Total Earned Points ÷ Total Points × 100")],
			[__("Outcome %"), __("Average achievement of yearly outcome targets from 1 July, each capped at 100%")],
			[__("Overall %"), this.kpi_weight_label(data)],
		]
			.map(([label, hint]) => `<th ${attrs} title="${frappe.utils.escape_html(hint)}">${label}</th>`)
			.join("");
	}

	/** Extra export columns so earned points can be recomputed from the file. */
	kpi_export_columns() {
		const lines = ((this.data.totals || {}).points_breakdown || []).filter(
			(l) => !l.score_mode || l.score_mode === "Monthly"
		);
		const find = (r, key) => (r.points_breakdown || []).find((l) => l.key === key) || {};
		const cols = [];
		lines.forEach((l) => {
			const label = l.key === "visits" ? "Visits" : l.label || l.key;
			cols.push({ label: `Scored: ${label}`, value: (r) => flt(find(r, l.key).actual) });
			cols.push({ label: `Points each: ${label}`, value: (r) => flt(find(r, l.key).points) });
		});
		return cols;
	}

	csv_header(h) {
		const text = String(h || "");
		return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
	}

	export_csv() {
		if (!this.data || !(this.data.rows || []).length) {
			frappe.msgprint(__("No data to export."));
			return;
		}
		const extraCols = this.kpi_export_columns();
		const headers = [
			"Name",
			"Type / Division",
			"Followup & Other Visits",
			"New",
			"Meetings",
			"M&E Visits",
			"Schools Attended",
			"Participants",
			...this.kpi_columns_without_visits(this.data).map((c) => c.label),
			"Expenses",
			"Visited Days",
			"Total Visits",
			"Working Days",
			"Daily Target Points",
			"Total Points",
			"Total Earned Points",
			"Activity %",
			"Outcome %",
			"Overall %",
			...extraCols.map((c) => c.label),
		];
		const lines = [headers.map((h) => this.csv_header(h)).join(",")];
		const kpiCols = this.kpi_columns(this.data);
		const csvRows = [...(this.data.rows || [])].sort(
			(a, b) => flt(b.percentage) - flt(a.percentage) || String(a.employee_name || "").localeCompare(String(b.employee_name || "")),
		);
		csvRows.forEach((r) => {
			lines.push(
				[
					`"${(r.label || "").replace(/"/g, '""')}"`,
					`"${(r.division || r.region_label || "").replace(/"/g, '""')}"`,
					r.followup || 0,
					r.new || 0,
					r.meetings || 0,
					this.me_visits(r),
					r.schools || 0,
					r.participants || 0,
					...this.kpi_columns_without_visits(this.data).map((c) => r[c.key] || 0),
					r.expenses || 0,
					r.visited_days || 0,
					r.visits || 0,
					r.working_days || 0,
					r.per_day_points || 0,
					r.total_points || 0,
					r.earned_points || 0,
					r.activity_pct || 0,
					r.outcome_pct || 0,
					r.percentage || 0,
					...extraCols.map((c) => c.value(r)),
				].join(",")
			);
		});
		const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
		const url = URL.createObjectURL(blob);
		const a = document.createElement("a");
		a.href = url;
		a.download = `sme-summary-${this.data.from_date}-${this.data.to_date}.csv`;
		a.click();
		URL.revokeObjectURL(url);
	}
};

function flt(v) {
	const n = parseFloat(v);
	return isNaN(n) ? 0 : n;
}

function cint(v) {
	const n = parseInt(v, 10);
	return isNaN(n) ? 0 : n;
}
