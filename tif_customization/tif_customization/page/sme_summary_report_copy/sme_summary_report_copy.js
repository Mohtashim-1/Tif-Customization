// Bundled so this page and its drill-down helpers always come from the same release.
{% include "tif_customization/public/js/field_visit_drilldown.js" %}

frappe.pages["sme-summary-report-copy"].on_page_load = function (wrapper) {
	// Load the copy bundled with this page. /assets files stay cached in browsers until the next bench build.
	frappe.assets.eval_assets("/assets/tif_customization/js/field_visit_drilldown.js", "");
	Promise.resolve().then(() => {
		frappe.tif_customization = frappe.tif_customization || {};
		frappe.tif_customization.hide_school_unapproved = true;
		const page = frappe.ui.make_app_page({
			parent: wrapper,
			title: __("SME and Supervisor Report"),
			single_column: true,
		});
		new frappe.tif_customization.SMESummaryReportCopy(page).make();
	});
};

frappe.pages["sme-summary-report-copy"].on_page_show = function () {
	frappe.tif_customization = frappe.tif_customization || {};
	frappe.tif_customization.hide_school_unapproved = true;
};

frappe.tif_customization = frappe.tif_customization || {};

// Keep in step with CLIENT_BUILD in sme_report_client.py.
frappe.tif_customization.SME_REPORT_CLIENT_BUILD = 2;

frappe.tif_customization.SMESummaryReportCopy = class SMESummaryReportCopy {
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
					.sme-sum-table{width:100%;border-collapse:separate;border-spacing:0;font-size:12px;min-width:2800px}
					.sme-sum-table thead tr:nth-child(2) th.activity-col,
					.sme-sum-table thead tr:nth-child(3) th.activity-col{font-size:10px;line-height:1.2;max-width:120px;white-space:normal}
					.sme-sum-table thead tr:first-child th.outcome-group{background:#fef3c7}
					.sme-sum-table thead tr:nth-child(2) th.outcome-col{background:#fffbeb;font-size:10px;line-height:1.2;max-width:100px;white-space:normal}
					.sme-sum-table th,.sme-sum-table td{padding:7px 8px;border:1px solid var(--border-color,#e5e7eb);vertical-align:middle}
					.sme-sum-table thead th{
						position:sticky;
						background:#f3f4f6;
						text-align:center;
						font-weight:600;
						white-space:normal;
						line-height:1.25;
						box-shadow:0 1px 0 #e5e7eb;
					}
					.sme-sum-table thead tr:first-child th{white-space:nowrap}
					.sme-sum-table thead tr:first-child th{top:0;z-index:5}
					.sme-sum-table thead tr:nth-child(2) th{top:var(--sme-sum-thead-row1,38px);z-index:4}
					.sme-sum-table thead tr:nth-child(3) th{top:var(--sme-sum-thead-row2,76px);z-index:3}
					.sme-sum-table thead tr:nth-child(2) th[rowspan="2"]{z-index:6}
					/* Freeze Name → Province. No rowspan on these cells — sticky+rowspan breaks in Chrome. */
					.sme-sum-table th.freeze-col,
					.sme-sum-table td.freeze-col{
						position:sticky;
						background:#fff;
						z-index:2;
						box-sizing:border-box;
						white-space:normal;
						overflow:visible;
						word-break:break-word;
						line-height:1.3;
						vertical-align:middle;
					}
					.sme-sum-table thead th.freeze-col{
						background:#f3f4f6 !important;
						/* Above scrolling sticky headers so sideways scroll does not cover labels */
						z-index:20;
						white-space:normal;
					}
					.sme-sum-table thead tr:first-child th.freeze-col{top:0;z-index:22}
					.sme-sum-table thead tr:nth-child(2) th.freeze-col{top:var(--sme-sum-thead-row1,38px);z-index:21}
					.sme-sum-table thead tr:nth-child(3) th.freeze-col{top:var(--sme-sum-thead-row2,76px);z-index:20}
					.sme-sum-table thead th.freeze-pad{
						/* Spacer cells under Name→Province labels (no rowspan — Chrome sticky bug) */
						color:transparent;
						user-select:none;
						pointer-events:none;
					}
					.sme-sum-table tfoot th.freeze-col{
						background:#f9fafb !important;
						z-index:15;
					}
					.sme-sum-table th.freeze-0,
					.sme-sum-table td.freeze-0{
						left:0;
						min-width:220px;
						width:220px;
					}
					.sme-sum-table th.freeze-1,
					.sme-sum-table td.freeze-1{
						left:220px;
						min-width:200px;
						width:200px;
					}
					.sme-sum-table th.freeze-2,
					.sme-sum-table td.freeze-2{
						left:420px;
						min-width:120px;
						width:120px;
					}
					.sme-sum-table th.freeze-3,
					.sme-sum-table td.freeze-3{
						left:540px;
						min-width:150px;
						width:150px;
						box-shadow:2px 0 6px rgba(15,23,42,.12);
					}
					.sme-sum-table td.freeze-0,
					.sme-sum-table td.freeze-1,
					.sme-sum-table td.freeze-2,
					.sme-sum-table td.freeze-3{z-index:8}
					.sme-sum-table .sme-low td.freeze-col{background:#fef2f2 !important}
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
					.sme-sum-table .me-col,.sme-sum-table .visit-mon-col{background:#f5f3ff;font-weight:600;color:#5b21b6}
					.sme-sum-table .me-col.sme-click,.sme-sum-table .visit-mon-col.sme-click{color:#6d28d9}
					.sme-sum-table .me-col.sme-click:hover,.sme-sum-table .visit-mon-col.sme-click:hover{background:#ede9fe}
					.sme-sum-table thead tr:first-child th.activity-group{background:#ccfbf1}
					.sme-sum-table thead tr:nth-child(2) th.visit-group{background:#99f6e4}
					.sme-sum-table thead tr:nth-child(3) th.visit-col,.sme-sum-table thead tr:nth-child(3) th.activity-col{background:#f0fdfa}
					.sme-sum-title{text-align:center;font-size:18px;font-weight:700;margin:8px 0 14px}
					.sme-sum-meta{text-align:center;font-size:12px;color:#6b7280;margin-bottom:12px}
					.sme-sum-kpi-groups{display:flex;flex-direction:column;gap:12px;margin:0 0 14px}
					.sme-sum-kpi-sep{border:0;border-top:1px solid #cbd5e1;margin:6px 0 2px;width:100%}
					.sme-sum-kpi-group__title{font-size:12px;font-weight:700;color:#475569;margin:0 0 8px;text-transform:uppercase;letter-spacing:.04em}
					.sme-sum-kpis{display:grid;grid-template-columns:repeat(auto-fill,minmax(140px,160px));gap:10px;justify-content:start}
					.sme-sum-kpis + .sme-sum-kpis{margin-top:10px}
					.sme-sum-kpi{border:1px solid var(--border-color,#e5e7eb);border-top:4px solid #64748b;border-radius:10px;background:#fff;padding:12px 12px;box-shadow:0 2px 8px rgba(15,23,42,.05);max-width:160px;min-width:140px;overflow:hidden;box-sizing:border-box}
					.sme-sum-kpi--spacer{visibility:hidden;pointer-events:none;border:0;background:transparent;box-shadow:none;min-height:1px}
					.sme-sum-kpi[data-visit-metric],.sme-sum-kpi[data-points-kind],.sme-sum-kpi[data-card-kind]{cursor:pointer}
					.sme-sum-kpi[data-visit-metric]:hover,.sme-sum-kpi[data-points-kind]:hover,.sme-sum-kpi[data-card-kind]:hover{box-shadow:0 4px 14px rgba(15,23,42,.12)}
					.sme-sum-kpi.sme-sum-kpi--linked-hl{
						box-shadow:0 0 0 2px #0d9488,0 6px 18px rgba(13,148,136,.22)!important;
						background:#f0fdfa!important;
						transform:translateY(-1px);
						transition:box-shadow .15s ease,background .15s ease,transform .15s ease;
					}
					.sme-sum-kpi[data-highlight-targets]{position:relative}
					.sme-sum-kpi[data-highlight-targets]:hover{
						box-shadow:0 0 0 2px #334155,0 6px 18px rgba(15,23,42,.16)!important;
					}
					.sme-sum-kpi__label{color:#64748b;font-size:11px;margin-bottom:6px;line-height:1.25;overflow-wrap:anywhere;word-break:break-word}
					.sme-sum-kpi__label-row{display:flex;flex-direction:column;align-items:flex-start;gap:4px;margin-bottom:6px}
					.sme-sum-kpi__label-row .sme-sum-kpi__label{margin-bottom:0;width:100%}
					.sme-sum-kpi__badge{display:inline-block;max-width:100%;padding:1px 6px;border-radius:999px;border:1px solid #f59e0b;background:#fffbeb;color:#b45309;font-size:9px;font-weight:700;letter-spacing:.02em;text-transform:uppercase;line-height:1.4;white-space:nowrap}
					.sme-sum-kpi__value{color:#0f172a;font-size:22px;font-weight:700;line-height:1.1;font-variant-numeric:tabular-nums}
					.sme-sum-kpi__hint{margin-top:6px;font-size:10px;color:#94a3b8;overflow-wrap:anywhere;word-break:break-word}
					.sme-sum-kpi--followup,.sme-sum-kpi--new,.sme-sum-kpi--marketing{border-top-color:#0d9488}
					.sme-sum-kpi--workshop-arranged{border-top-color:#d97706}
					.sme-sum-kpi--workshop{
						background:#eef2ff;border-top-color:#6366f1
					}
					.sme-sum-kpi--meeting{border-top-color:#ca8a04}
					.sme-sum-kpi--active,.sme-sum-kpi--inactive,.sme-sum-kpi--me{border-top-color:#7c3aed}
					.sme-sum-kpi--schools,.sme-sum-kpi--participants,.sme-sum-kpi--training{border-top-color:#ea580c}
					.sme-sum-kpi--expenses{border-top-color:#b45309}
					.sme-sum-kpi--visited{border-top-color:#2563eb}
					.sme-sum-kpi--visits,.sme-sum-kpi--half_day,.sme-sum-kpi--full_day{border-top-color:#1d4ed8}
					.sme-sum-kpi--ulama{border-top-color:#0891b2}
					.sme-sum-kpi--teachers{border-top-color:#0284c7}
					.sme-sum-kpi--headoffice{border-top-color:#6366f1}
					.sme-sum-kpi--headoffice-visit,
					.sme-sum-kpi--academic,
					.sme-sum-kpi--academic-task,
					.sme-sum-kpi--other-official{background:#eef2ff;border-top-color:#6366f1}
					.sme-sum-kpi--quiz{border-top-color:#c026d3}
					.sme-sum-kpi--co_curricular{border-top-color:#9333ea}
					.sme-sum-kpi--grand{border-top-color:#334155}
					.sme-sum-kpi--school{border-top-color:#0f766e}
					.sme-sum-kpi--points{border-top-color:#2563eb}
					.sme-sum-kpi--earned{border-top-color:#0f766e}
					.sme-sum-kpi--pct{border-top-color:#059669}
					.sme-sum-kpi--sme{border-top-color:#475569}
					.sme-sum-kpi--supervisor{border-top-color:#7c2d12}
					.sme-sum-kpi--outcome{border-top-color:#ca8a04}
					.sme-sum-kpi--volunteers,
					.sme-sum-kpi--enrolment,
					.sme-sum-kpi--workshop-participants{background:#ecfdf5;border-top-color:#059669}
					.sme-sum-kpi--model-a{border-top-color:#b45309}
					.sme-sum-kpi--model-b{border-top-color:#c2410c}
					.sme-sum-kpi--model-c{border-top-color:#9a3412}
					@media print{
						@page{size:A4 landscape;margin:8mm}
						html,body{width:100%!important;height:auto!important;overflow:visible!important;background:#fff!important}
						.navbar,.page-head,.layout-side-section,.layout-side-section,.desk-sidebar,.page-actions,.page-form-actions,.sme-sum-filters,.sme-sum-note,.sme-sum-break,.no-print{display:none!important}
						.layout-main,.layout-main-section-wrapper,.layout-main-section,.page-content,.page-container,.container,.sme-sum{padding:0!important;margin:0!important;max-width:none!important;width:100%!important;overflow:visible!important}
						.sme-sum-kpi__hint{display:none}
						.sme-sum-kpi{box-shadow:none;break-inside:avoid}
						.sme-sum-table-wrap{overflow:visible!important;border:none;border-radius:0}
						.sme-sum-table{width:100%!important;min-width:0!important;font-size:8px;table-layout:fixed}
						.sme-sum-table th.freeze-col,.sme-sum-table td.freeze-col{position:static!important;left:auto!important;box-shadow:none!important}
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
					<strong>Outcome %</strong> = average achievement of yearly outcome targets from 1 July, including achievement above 100%.
					<strong>KPI Activities</strong> are the Target Base counts that make up earned points
					(visits, workshops, Ulama meetings, academic, etc.). Only Marketing, Follow up and Monitoring visits earn visit points.
					Workshop score uses session count, not participant heads.
					<strong>Expenses</strong> are recorded Field Visit travel cost plus submitted Expense Claims only.
					If KM / travel cost was not entered, that visit adds Rs 0 — nothing is estimated.
					Click an Expenses amount in the table to see the recorded KM, rate, and formula.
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
			description: __("Used only if the SME has no Type / Division"),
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

		this.province = this.make_filter({
			label: __("Province"),
			fieldtype: "Select",
			fieldname: "province",
			options:
				"\nPunjab\nSindh\nKhyber Pakhtunkhwa\nBalochistan\nAzad Jammu & Kashmir\nGilgit-Baltistan\nIslamabad Capital Territory",
			description: __("Limit visit counts to this province"),
		});

		this.city = this.make_filter({
			label: __("City"),
			fieldtype: "Link",
			fieldname: "city",
			options: "City",
			description: __("Limit visit counts to this city"),
		});

		this.supervisor = this.make_filter({
			label: __("Supervisor"),
			fieldtype: "Autocomplete",
			fieldname: "supervisor",
			options: [],
			// Keep the value shown in the box even if the dropdown list was refreshed
			// (Autocomplete otherwise silently clears it and the report loads org-wide).
			ignore_validation: 1,
			description: __("Filter by Field Supervisor on SME (line manager, not HR Reports To)"),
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
							"tif_customization.tif_customization.page.sme_summary_report_copy.sme_summary_report_copy.get_sme_employee_query",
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
				? __("Field supervisors: {0} · {1} SMEs report to them ({2} with SMEs)", [
						total,
						officers,
						smeSup,
					])
				: __("No field supervisors found. Set Field Supervisor on each SME record.");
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

	/**
	 * Staff for visit drilldowns: card attr wins, else page SME filter.
	 * Never fall back to org-wide SME roster when an SME is selected.
	 */
	resolve_visit_staff(attrStaff) {
		const fromCard = String(attrStaff || "").trim();
		if (fromCard) return fromCard;
		const f = this.get_filters();
		return String(f.staff || f.employee || "").trim();
	}

	get_filters() {
		const month = this.get_current_month_range();
		const employee = this.employee.get_value() || "";
		return {
			from_date: this.from_date.get_value() || month.from_date,
			to_date: this.to_date.get_value() || month.to_date,
			working_days: this.working_days.get_value() || "",
			region: this.region.get_value() || "karachi",
			province: (this.province.get_value() || "").trim(),
			city: (this.city.get_value() || "").trim(),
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
				"tif_customization.tif_customization.page.sme_summary_report_copy.sme_summary_report_copy.get_report_data",
			args: { filters: { ...filters, client_build: frappe.tif_customization.SME_REPORT_CLIENT_BUILD } },
			callback: (r) => {
				if (!r.message) {
					$("#sme-sum-body").html(`<p class="text-danger">${__("Failed to load.")}</p>`);
					return;
				}
				const version = r.message.script_version;
				if (version && this.script_version && version !== this.script_version) {
					// The report was updated while this tab was open.
					localStorage.removeItem("_page:sme-summary-report-copy");
					window.location.reload();
					return;
				}
				this.script_version = version;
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
		// inline: avoid <div style='text-align:right'>…</div> from Int formatter
		// (that HTML broke data-card-count → dialog titles showed 0).
		return frappe.format(n || 0, { fieldtype: "Int" }, { inline: 1 });
	}

	fmt_days(n) {
		const v = flt(n || 0);
		if (Math.abs(v - Math.round(v)) < 0.001) return Math.round(v).toLocaleString();
		return v.toLocaleString(undefined, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
	}

	fmt_cur(n) {
		return frappe.format(n || 0, { fieldtype: "Currency" });
	}

	fmt_score(n) {
		return frappe.format(flt(n || 0), { fieldtype: "Float", precision: 2 }, { inline: 1 });
	}

	fmt_pct(n) {
		return `${this.fmt_score(n)}%`;
	}

	me_visits(row) {
		if (!row) return 0;
		if (row.me != null && row.me !== "") return row.me;
		return cint(row.active) + cint(row.inactive);
	}

	/** Visits block: Marketing → Follow up → Monitoring → Total (same names as KPI cards). */
	visit_columns() {
		return [
			{
				label: __("Marketing Visit"),
				metric: "marketing",
				value: (r) => (r.marketing != null && r.marketing !== "" ? r.marketing : r.new),
			},
			{ label: __("Follow up Visit"), metric: "followup", value: (r) => r.followup },
			{
				label: __("Monitoring Visit (M&E)"),
				metric: "monitoring",
				value: (r) => this.me_visits(r),
				cellClass: "visit-mon-col",
			},
			{
				label: __("Total School Visits"),
				metric: "school_visits",
				value: (r) =>
					cint(r.marketing != null && r.marketing !== "" ? r.marketing : r.new) +
					cint(r.followup) +
					this.me_visits(r),
				hint: __("Marketing Visit + Follow up Visit + Monitoring Visit (M&E)"),
			},
		];
	}

	click_td(n, metric, staff, extraClass = "", opts = {}) {
		const staffAttr = staff ? ` data-visit-staff="${frappe.utils.escape_html(staff)}"` : "";
		const cls = extraClass ? ` ${extraClass}` : "";
		const ytdAttr = opts.useYtd ? ` data-use-ytd="1"` : "";
		return `<td class="num sme-click${cls}" data-visit-metric="${metric}"${staffAttr}${ytdAttr} title="${__("Click to see Field Visits")}">${this.fmt(n)}</td>`;
	}

	expense_td(src, staff) {
		const staffAttr = staff ? ` data-expense-staff="${frappe.utils.escape_html(staff)}"` : "";
		return `<td class="num sme-click" data-expense-detail="1"${staffAttr} title="${__(
			"Click to see KM, rate, and how this expense is computed"
		)}">${this.fmt_cur(src.expenses)}</td>`;
	}

	outcome_columns(data) {
		const onlineCol = {
			key: "outcome_online_participants",
			label: __("Online Workshop Participants SME"),
			short_label: __("Online Workshop Participants SME"),
			metric: "online_participants",
		};
		const fallback = [
			{ key: "outcome_enrolment", label: __("Enrollment of Participants in Online Course through SME"), short_label: __("Enrollment of Participants in Online Course through SME"), metric: "enrolment" },
			{ key: "outcome_quiz", label: __("Quiz Arranged"), short_label: __("Quiz Arranged"), metric: "quiz" },
			{ key: "outcome_co_curricular", label: __("Staff Activity / Exhibition / Demo Class"), short_label: __("Staff Activity / Exhibition / Demo Class"), metric: "co_curricular" },
			{
				key: "outcome_new_schools",
				label: __("New Active Registered School"),
				short_label: __("New Active Registered School"),
				metric: "new_schools",
			},
			{ key: "outcome_workshop_registration", label: __("Onsite Workshop Participants"), short_label: __("Onsite Workshop Participants"), metric: "workshop_registration" },
			onlineCol,
			{ key: "outcome_volunteers", 
				label: __("Volunteers enrolled through SME"), 
				short_label: __("Volunteers enrolled through SME"), 
				inProgress: true,
				metric: "volunteers" },
		];
		const cols = [...((data && data.outcome_columns) || fallback)];
		// Always keep Online column right after Workshop Participants.
		if (!cols.some((c) => c.key === onlineCol.key || c.metric === "online_participants")) {
			const idx = cols.findIndex(
				(c) => c.key === "outcome_workshop_registration" || c.metric === "workshop_registration"
			);
			if (idx >= 0) cols.splice(idx + 1, 0, onlineCol);
			else cols.push(onlineCol);
		}
		return cols;
	}

	outcome_subcolumns(data) {
		return this.outcome_columns(data)
			.filter((col) => !["model_school_a", "model_school_b", "model_school_c"].includes(col.metric || ""))
			.map((col) => {
				// Keep (Onsite)/(Online) in the label; do not strip at first "(".
				let label = (col.short_label || col.shortLabel || col.label || "").trim();
				if (col.metric === "workshop_registration") {
					label = __("Onsite Workshop Participants");
				} else if (col.metric === "online_participants") {
					label = __("Online Workshop Participants SME");
				}
				const isNewReg = col.metric === "new_schools";
				return {
					...col,
					label,
					short_label: label,
					header: isNewReg ? label : `${label} (${__("1 July to date")})`,
					shortHeader: isNewReg ? label : `${label} ${__("1 July to date")}`,
				};
			});
	}

	outcome_tds(src, staff, data) {
		return this.outcome_subcolumns(data)
			.map((col) =>
				this.click_td(src[col.key], col.metric, staff, "outcome-col", { useYtd: true })
			)
			.join("");
	}

	points_td(value, kind, row, html) {
		const emp = (row && (row.employee || row.employee_name || row.user_id)) || "";
		const extra = kind === "pct" ? "score-col" : "pts-col";
		return `<td class="num sme-click ${extra}" data-points-kind="${kind}" data-employee="${frappe.utils.escape_html(
			emp
		)}" title="${__("Click to see how this is calculated")}">${html}</td>`;
	}

	kpi_columns(data) {
		return (
			(data && data.kpi_columns) || [
				{
					key: "workshop_arranged",
					label: __("Workshop Arranged"),
					metric: "workshop_arranged",
				},
				{
					key: "workshop",
					label: __("Workshop Conducted through SME (Onsite)"),
					metric: "workshop_conducted",
					value: (r) => cint(r.workshop),
				},
				{
					key: "meeting_ulama",
					label: __("Meeting / Ulama and Educationist"),
					metric: "meeting_ulama",
				},
				{
					key: "teachers_training_meeting",
					label: __("Teachers Training Meeting (Onsite School)"),
					metric: "teachers_training_meeting",
				},
				{
					key: "headoffice_visit",
					label: __("Head Office / Regional Office / Out of Station Visit"),
					metric: "headoffice_visit",
				},
				{ key: "academic_task", label: __("Academic Task (Content Development)"), metric: "academic_task" },
				{ key: "other_official", label: __("Other Official Tasks"), metric: "other_official" },
			]
		);
	}

	activity_table_columns(data) {
		return [...this.visit_columns(), ...this.kpi_columns(data)];
	}

	activity_tds(src, staff, data) {
		return this.activity_table_columns(data || this.data)
			.map((col) => {
				const val = col.value ? col.value(src) : src[col.key];
				return this.click_td(val, col.metric || col.key, staff, col.cellClass || "activity-col");
			})
			.join("");
	}

	/** Period cards that stay under Outcomes (none currently — HO/Academic/Other moved to Activity). */
	outcome_period_columns(data) {
		const keys = new Set([]);
		return this.kpi_columns(data).filter((col) => keys.has(col.key));
	}

	/** Workshop / Ulama / Teachers Training / Head Office / Academic / Other Official under Activity. */
	activity_extra_columns(data) {
		const keys = new Set([
			"workshop",
			"meeting_ulama",
			"teachers_training_meeting",
			"headoffice_visit",
			"academic_task",
			"other_official",
		]);
		return this.kpi_columns(data).filter((col) => keys.has(col.key));
	}

	outcome_ytd_columns(data) {
		return this.outcome_columns(data).filter(
			(col) =>
				!["model_school_a", "model_school_b", "model_school_c", "new_schools"].includes(
					col.metric || ""
				)
		);
	}

	kpi_card_groups(data) {
		const k = data.kpis || {};
		const t = data.totals || {};
		const activityCards = [
			{
				label: __("Marketing Visit"),
				value: this.fmt(k.marketing),
				style: "new",
				metric: "marketing",
				hint: __(
					"Same as New School Visit: Visits or Marketing with category New, plus Registration of New Schools.",
				),
			},
			{ label: __("Follow up Visit"), value: this.fmt(k.followup), style: "followup", metric: "followup" },
			{ label: __("Monitoring Visit (M&E)"), value: this.fmt(k.me), style: "me", metric: "monitoring" },
			...this.activity_extra_columns(data).map((col) => {
				const metric = col.metric || col.key;
				return {
					label: col.label,
					value: this.fmt(k[col.key]),
					style: (col.key || "activity").replace(/_/g, "-"),
					metric,
					hint:
						col.key === "workshop"
							? __("Workshop Conducted through SME (Onsite)")
							: undefined,
				};
			}),
		];
		const outcomeCards = [
			...this.outcome_period_columns(data).map((col) => ({
				label: col.label,
				value: this.fmt(k[col.key]),
				style: (col.key || "activity").replace(/_/g, "-"),
				metric: col.metric || col.key,
			})),
			...this.outcome_ytd_columns(data).flatMap((col) => {
				const fyKey = (col.metric || col.key || "").replace(/^outcome_/, "");
				const fy = (data.outcome_fy || {})[fyKey] || {};
				const actual = fy.actual != null ? fy.actual : t[col.key];
				const inProgressMetrics = new Set([
					"enrolment",
					"quiz",
					"co_curricular",
					"online_participants",
					"workshop_registration",
					"volunteers",
				]);
				let cardLabel = col.label;
				if (col.metric === "enrolment") {
					cardLabel = __("Enrollment of Participants in Online Course through SME");
				}
				const card = {
					label: cardLabel,
					value: this.fmt(actual),
					style:
						col.metric === "quiz"
							? "quiz"
							: col.metric === "co_curricular"
								? "co_curricular"
								: col.metric === "volunteers"
									? "volunteers"
									: col.metric === "enrolment"
										? "enrolment"
										: col.metric === "workshop_registration"
											? "workshop-participants"
											: col.metric === "online_participants"
												? "workshop-participants"
												: "outcome",
					metric: col.metric,
					outcomeFy: true,
					inProgress: inProgressMetrics.has(col.metric),
					hint:
						col.metric === "new_schools"
							? __(
									"Onboarded schools (Registration of New Schools / New visits){0}",
									[
										data.outcome_fy_label
											? ` · ${data.outcome_fy_label}`
											: "",
									]
								)
							: data.outcome_fy_label
								? data.outcome_fy_label
								: __("1 July to date"),
				};
				if (col.metric === "workshop_registration") {
					const ws = (data.outcome_fy || {}).workshop_conducted || {};
					return [
						{
							label: __("Workshop Conducted through SME (Onsite)"),
							value: this.fmt(ws.actual),
							style: "workshop",
							cardKind: "sme_onsite_sessions",
							outcomeFy: true,
							inProgress: true,
							hint: __("Onsite sessions · Teacher Training Dashboard · {0}", [
								data.outcome_fy_label || __("1 July to date"),
							]),
						},
						{
							...card,
							metric: "",
							cardKind: "sme_onsite_participants",
							hint: __("Participants of onsite sessions · Teacher Training Dashboard · {0}", [
								data.outcome_fy_label || __("1 July to date"),
							]),
						},
					];
				}
				return [card];
			}),
		];
		return [
			{
				title: __("Overview"),
				cards: [
					{
						label: __("Total SMEs"),
						value: this.fmt(k.sme_count),
						style: "sme",
						cardKind: "sme_count",
						hint: __("SMEs in this report"),
					},
					{
						label: __("Total School Visit"),
						value: this.fmt(cint(k.marketing) + cint(k.followup) + cint(k.me)),
						style: "sme",
						cardKind: "field_emp_summary",
						highlightTargets: "marketing,followup,monitoring",
						hint: __("Marketing Visit + Follow up Visit + Monitoring Visit (M&E)"),
					},
					{
						label: __("Number of School"),
						value: this.fmt(
							k.number_of_school != null ? k.number_of_school : cint(k.followup) + cint(k.new)
						),
						style: "followup",
						cardKind: "school_visit_officers",
						hint:
							k.number_of_school != null
								? __("Unique schools in Marketing Visits ({0}) + unique schools in Monitoring Visits ({1}).", [
										this.fmt(k.unique_marketing_schools),
										this.fmt(k.unique_me_schools),
								  ])
								: __("Follow up Visit + Marketing Visit schools in this period."),
					},
					{
						label: __("New Active Registered School"),
						count: cint(
							k.new_schools_period != null
								? k.new_schools_period
								: ((data.outcome_fy || {}).new_schools || {}).actual
						),
						value: this.fmt(
							k.new_schools_period != null
								? k.new_schools_period
								: ((data.outcome_fy || {}).new_schools || {}).actual
						),
						style: "outcome",
						metric: "new_schools",
						hint: __(
							"Visit From–To only: new schools with TIF services running (Registration of New Schools / New visits with books, workshops or programs). Not fiscal year."
						),
					},
					{
						label: __("Working Days"),
						value: this.fmt(data.working_days),
						style: "visited",
						hint: __("Usual working days for SMEs, excluding weekly offs and holidays. Each SME's target uses their own shift calendar and leave. Uses the Working Days filter when that is filled in."),
					},
					{
						label: __("Field Supervisors"),
						value: this.fmt(k.supervisor_count),
						style: "supervisor",
						cardKind: "supervisor_list",
						hint: __("SMEs who manage other SMEs"),
					},
				],
			},
			{
				title: __("Activity (period)"),
				cards: activityCards,
			},
			{
				title: __("Outcomes (1 July to date)"),
				separator: true,
				rows: [
					outcomeCards,
					[
						{
							label: __("Active Schools"),
							value: this.fmt(((data.outcome_fy || {}).active_schools || {}).actual),
							style: "model-a",
							cardKind: "total_schools_by_province",
							outcomeFy: true,
							hint: __(
								"Active + New Active Registered School. Click for province-wise school counts."
							),
						},
						{
							label: __("Model 0 (No Program Selected)"),
							value: this.fmt(((data.outcome_fy || {}).model_school_0 || {}).actual),
							style: "model-c",
							metric: "model_school_0",
							outcomeFy: true,
							hint: __("Schools with no TIF program running."),
						},
						{
							label: __("Total Schools"),
							value: this.fmt(((data.outcome_fy || {}).total_schools || {}).actual),
							style: "grand",
							cardKind: "total_schools_by_province",
							outcomeFy: true,
							hint: __(
								"Active + Active New + Model 0 (no double-count). Click for province-wise school counts."
							),
						},
						// 4 empty card slots after Total Schools
						{ spacer: true },
						{ spacer: true },
						{ spacer: true },
						{ spacer: true },
						{
							label: __("New Active Registered School"),
							count: cint(
								(
									(data.outcome_fy || {}).new_schools_ytd ||
									(data.outcome_fy || {}).new_schools ||
									{}
								).actual
							),
							value: this.fmt(
								(
									(data.outcome_fy || {}).new_schools_ytd ||
									(data.outcome_fy || {}).new_schools ||
									{}
								).actual
							),
							style: "outcome",
							cardKind: "active_school_by_staff",
							highlightTargets: "model_school_a,model_school_b,model_school_c",
							outcomeFy: true,
							hint: __(
								"Fiscal year only ({0}): new schools with TIF services running from 1 July to date. Not Visit From–To. Model A + B + C.",
								[data.outcome_fy_label || __("1 July to date")]
							),
						},
						{
							label: __("Inactive Schools"),
							value: this.fmt(((data.outcome_fy || {}).inactive_schools || {}).actual),
							style: "me",
							metric: "inactive_schools",
							outcomeFy: true,
							hint: __(
								"Visited schools marked Inactive on the Field Visit (activity or school status). Different from Model 0 (no program selected)."
							),
						},
					],
					[
						{
							label: __("Model A"),
							value: this.fmt(((data.outcome_fy || {}).model_school_a || {}).actual),
							style: "model-a",
							metric: "model_school_a",
							outcomeFy: true,
							hint: __("Newly registered schools in 3 departments. Model A + B + C = New Active Registered School."),
						},
						{
							label: __("Model B"),
							value: this.fmt(((data.outcome_fy || {}).model_school_b || {}).actual),
							style: "model-b",
							metric: "model_school_b",
							outcomeFy: true,
							hint: __("Newly registered schools in 2 departments. Model A + B + C = New Active Registered School."),
						},
						{
							label: __("Model C"),
							value: this.fmt(((data.outcome_fy || {}).model_school_c || {}).actual),
							style: "model-c",
							metric: "model_school_c",
							outcomeFy: true,
							hint: __("Other newly registered schools. Model A + B + C = New Active Registered School."),
						},
						{
							label: __("Number of School (Monthly)"),
							value: this.fmt(
								((data.schools_monthly || {}).totals || {}).number_of_school
							),
							style: "schools",
							cardKind: "schools_monthly",
							outcomeFy: true,
							hint: __(
								"Click for month-wise Number of School breakup (unique schools in Marketing visits + unique schools in Monitoring visits, per month)."
							),
						},
					],
					this.schools_monthly_cards(data),
				],
			},
		];
	}

	schools_monthly_cards(data) {
		const rows = ((data && data.schools_monthly) || {}).rows || [];
		if (!rows.length) {
			return [
				{
					label: __("Number of School — Monthly Breakup"),
					value: "—",
					style: "schools",
					cardKind: "schools_monthly",
					hint: __("No monthly school data for this period."),
				},
			];
		}
		return rows.map((row) => ({
			label: row.month_label || row.month || __("Month"),
			value: this.fmt(row.number_of_school),
			count: row.number_of_school,
			style: "schools",
			cardKind: "schools_monthly",
			outcomeFy: true,
			hint: __(
				"Number of School in {0}: {1} · Total Schools: {2}",
				[
					row.month_label || row.month || "",
					cint(row.number_of_school),
					cint(row.total),
				]
			),
		}));
	}

	kpi_style_for_metric(metric, group) {
		const m = String(metric || "").toLowerCase();
		if (m.includes("followup")) return "followup";
		if (m === "new" || m.includes("new_school") || m.includes("marketing")) return "new";
		if (m.includes("monitor") || m === "me") return "me";
		if (m.includes("workshop_registration") || m.includes("participant")) return "workshop-participants";
		if (m.includes("workshop")) return "workshop";
		if (m.includes("meeting") || m.includes("ulama")) return "meeting";
		if (m.includes("teacher")) return "teachers";
		if (m.includes("headoffice")) return "headoffice";
		if (m.includes("academic")) return "academic-task";
		if (m.includes("other_official") || m.includes("other-official")) return "other-official";
		if (m.includes("quiz")) return "quiz";
		if (m.includes("co_curricular") || m.includes("co-curricular")) return "co_curricular";
		if (m.includes("volunteer") || m.includes("enrol")) return "enrolment";
		if (m.includes("visited") || m.includes("present")) return "visited";
		if (m.includes("school_visit") || m.includes("visits")) return "visits";
		if (String(group || "").toLowerCase().includes("outcome")) return "outcome";
		return "sme";
	}

	render_kpi_card(card) {
		if (card && card.spacer) {
			return `<div class="sme-sum-kpi sme-sum-kpi--spacer" aria-hidden="true"></div>`;
		}
		const attrs = [];
		if (card.metric) attrs.push(`data-visit-metric="${frappe.utils.escape_html(card.metric)}"`);
		if (card.metric) attrs.push(`data-highlight-id="${frappe.utils.escape_html(card.metric)}"`);
		if (card.highlightId) attrs.push(`data-highlight-id="${frappe.utils.escape_html(card.highlightId)}"`);
		if (card.highlightTargets) {
			attrs.push(`data-highlight-targets="${frappe.utils.escape_html(card.highlightTargets)}"`);
		}
		if (card.staff) attrs.push(`data-visit-staff="${frappe.utils.escape_html(card.staff)}"`);
		if (card.useYtd) attrs.push(`data-use-ytd="1"`);
		if (card.outcomeFy) attrs.push(`data-outcome-fy="1"`);
		if (card.pointsKind) attrs.push(`data-points-kind="${frappe.utils.escape_html(card.pointsKind)}"`);
		if (card.cardKind) attrs.push(`data-card-kind="${frappe.utils.escape_html(card.cardKind)}"`);
		if (card.label) attrs.push(`data-card-label="${frappe.utils.escape_html(card.label)}"`);
		const rawCount =
			card.count != null && card.count !== ""
				? card.count
				: card.value != null && card.value !== ""
					? String(card.value).replace(/[^\d.-]/g, "")
					: "";
		if (rawCount !== "" && rawCount != null) {
			attrs.push(`data-card-count="${frappe.utils.escape_html(String(rawCount))}"`);
		}
		const clickable = card.metric || card.pointsKind || card.cardKind;
		const hint = card.hint != null ? card.hint : clickable ? __("Click to see details") : __("Period total");
		const badge = card.inProgress
			? `<span class="sme-sum-kpi__badge">${__("In progress")}</span>`
			: "";
		const labelBlock = badge
			? `<div class="sme-sum-kpi__label-row"><div class="sme-sum-kpi__label">${card.label}</div>${badge}</div>`
			: `<div class="sme-sum-kpi__label">${card.label}</div>`;
		return `
			<div class="sme-sum-kpi sme-sum-kpi--${card.style}" ${attrs.join(" ")} title="${clickable ? __("Click to see details") : ""}">
				${labelBlock}
				<div class="sme-sum-kpi__value">${card.value}</div>
				${hint ? `<div class="sme-sum-kpi__hint">${hint}</div>` : ""}
			</div>`;
	}

	render_kpi_cards(data) {
		const groups = this.kpi_card_groups(data);
		return `<div class="sme-sum-kpi-groups">${groups
			.map(
				(group) => `
			${group.separator ? `<hr class="sme-sum-kpi-sep">` : ""}
			<div class="sme-sum-kpi-group">
				<div class="sme-sum-kpi-group__title">${group.title}</div>
				${(group.rows || [group.cards])
					.map(
						(cards) =>
							`<div class="sme-sum-kpis">${cards.map((c) => this.render_kpi_card(c)).join("")}</div>`
					)
					.join("")}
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
		const visitCols = this.visit_columns();
		const kpiCols = this.kpi_columns(data);
		const activityCols = [...visitCols, ...kpiCols];
		const outcomeCols = this.outcome_subcolumns(data);
		const colCount = 4 + activityCols.length + outcomeCols.length + 3 + 5;

		const tail_tds = (src, visitStaff, expenseStaff) => `
					${this.expense_td(src, expenseStaff)}
					${this.click_td(src.visited_days, "visited_days", visitStaff)}
					<td class="num" title="${__("Days with check-in and check-out (same as Individual Attendance Sheet)")}">${this.fmt_days(src.present_days)}</td>`;

		const body = rows.length
			? rows
					.map((r) => {
						const staff = r.employee_name || r.user_id || "";
						const expenseStaff = r.employee || r.employee_name || r.user_id || "";
						const low = flt(r.percentage) < 50;
						return `
				<tr class="${low ? "sme-low" : ""}">
					<td class="left freeze-col freeze-0" title="${frappe.utils.escape_html(r.label || "")}">${frappe.utils.escape_html(r.label || "")}</td>
					<td class="freeze-col freeze-1" title="${frappe.utils.escape_html(r.employment_type || "")}">${frappe.utils.escape_html(r.employment_type || "—")}</td>
					<td class="freeze-col freeze-2" title="${frappe.utils.escape_html(r.division || r.region_label || "")}">${frappe.utils.escape_html(r.division || r.region_label || "—")}</td>
					<td class="freeze-col freeze-3" title="${frappe.utils.escape_html(r.province || "")}">${frappe.utils.escape_html(r.province || "—")}</td>
					${this.activity_tds(r, staff, data)}
					${this.outcome_tds(r, staff, data)}
					${tail_tds(r, staff, expenseStaff)}
					${this.kpi_cells(r)}
				</tr>`;
					})
					.join("")
			: `<tr><td colspan="${colCount}" class="text-center text-muted">${__("No SMEs found")}</td></tr>`;

		$("#sme-sum-body").html(`
			<div class="sme-sum-title">${__("Summary")} (${__("Visit Date")}: ${fromLabel} ${__("to")} ${toLabel})</div>
			${this.render_kpi_cards(data)}
			<div class="sme-sum-break">
				<strong>${__("Activity counts are clickable.")}</strong>
				${__("Same activities as SME KPI Details — Visits (Marketing, Monitoring, Follow up) plus Target Base KPI rows.")}
				${__("Click a number to open Field Visits. Click Expenses to see recorded KM, rate, and how the amount is computed. Blank KM is not estimated. Click Total Points / Earned Points / Activity % for the points breakdown.")}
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
				&nbsp;|&nbsp;
				${__("Outcomes from 1 July to date")}: <strong>${frappe.utils.escape_html(
					frappe.datetime.str_to_user(data.ytd_from || data.from_date)
				)} – ${toLabel}</strong>
				${data.fiscal_year_label ? `&nbsp;|&nbsp; ${__("FY")}: <strong>${frappe.utils.escape_html(data.fiscal_year_label)}</strong>` : ""}
			</div>
			<p class="text-muted small" style="margin:0 0 6px;">${__(
				"Scroll inside the table box below — headers stay fixed vertically; Name through Province stay frozen while you scroll sideways."
			)}</p>
			<div class="sme-sum-table-wrap">
				<table class="sme-sum-table">
					<thead>
						<tr>
							<th class="left freeze-col freeze-0">${__("Name")}</th>
							<th class="freeze-col freeze-1">${__("Employee Type")}</th>
							<th class="freeze-col freeze-2">${__("Type / Division")}</th>
							<th class="freeze-col freeze-3">${__("Province")}</th>
							<th colspan="${activityCols.length}" class="group activity-group">${__("Activity (period)")}</th>
							<th colspan="${outcomeCols.length}" class="group outcome-group">${__("Outcomes (1 July to date)")}</th>
							<th colspan="3" class="group">${__("Totals")}</th>
							<th colspan="5" class="group">${__("KPI Points")}</th>
						</tr>
						<tr>
							<th class="left freeze-col freeze-0 freeze-pad" aria-hidden="true"></th>
							<th class="freeze-col freeze-1 freeze-pad" aria-hidden="true"></th>
							<th class="freeze-col freeze-2 freeze-pad" aria-hidden="true"></th>
							<th class="freeze-col freeze-3 freeze-pad" aria-hidden="true"></th>
							<th colspan="${visitCols.length}" class="group visit-group">${__("Visit")}</th>
							${kpiCols
								.map(
									(c) =>
										`<th rowspan="2" class="activity-col" title="${frappe.utils.escape_html(c.label)}">${frappe.utils.escape_html(
											c.label
										)}</th>`
								)
								.join("")}
							${outcomeCols
								.map(
									(c) =>
										`<th rowspan="2" class="outcome-col" title="${frappe.utils.escape_html(
											c.header || c.shortHeader
										)}">${frappe.utils.escape_html(c.shortHeader)}</th>`
								)
								.join("")}
							<th rowspan="2" title="${frappe.utils.escape_html(
								__("Click an amount to see KM, rate, and how travel expense is computed")
							)}">${__("Expenses")}</th>
							<th rowspan="2">${__("Visited Days")}</th>
							<th rowspan="2" title="${__("Days marked present on Employee Attendance in this date range")}">${__("Present Days")}</th>
							${this.kpi_headers(data, 'rowspan="2"')}
						</tr>
						<tr>
							<th class="left freeze-col freeze-0 freeze-pad" aria-hidden="true"></th>
							<th class="freeze-col freeze-1 freeze-pad" aria-hidden="true"></th>
							<th class="freeze-col freeze-2 freeze-pad" aria-hidden="true"></th>
							<th class="freeze-col freeze-3 freeze-pad" aria-hidden="true"></th>
							${visitCols
								.map(
									(c) =>
										`<th class="activity-col visit-col${c.cellClass ? ` ${c.cellClass}` : ""}" title="${frappe.utils.escape_html(
											c.title || c.label
										)}">${frappe.utils.escape_html(c.label)}</th>`
								)
								.join("")}
						</tr>
					</thead>
					<tbody>${body}</tbody>
					<tfoot>
						<tr>
							<th class="left freeze-col freeze-0">${__("Total")}</th>
							<th class="freeze-col freeze-1"></th>
							<th class="freeze-col freeze-2"></th>
							<th class="freeze-col freeze-3"></th>
							${this.activity_tds(t, "", data)}
							${this.outcome_tds(t, "", data)}
							${tail_tds(t, "", "")}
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
		const row2 = wrap.querySelector("thead tr:nth-child(2)");
		if (!row1) return;
		const h1 = Math.ceil(row1.getBoundingClientRect().height);
		const h2 = row2 ? Math.ceil(row2.getBoundingClientRect().height) : 0;
		if (h1 > 0) {
			wrap.style.setProperty("--sme-sum-thead-row1", `${h1}px`);
		}
		if (h1 > 0 && h2 > 0) {
			wrap.style.setProperty("--sme-sum-thead-row2", `${h1 + h2}px`);
		}
		// Freeze left offsets are fixed in CSS (Name 170 + Emp 140 + Div 120 + Prov 140).
		const resize = () => this.sync_sticky_table_header();
		if (!this._stickyHeaderResizeBound) {
			this._stickyHeaderResizeBound = true;
			$(window).on("resize.smeSumSticky", resize);
		}
	}

	bind_interactions() {
		const $root = $(".sme-sum");
		const me = this;

		$root.off(
			"click.smeSumVisit click.smeSumPoints click.smeSumCard click.smeSumExpense mouseenter.smeSumHl mouseleave.smeSumHl"
		);

		$root.on("mouseenter.smeSumHl", "[data-highlight-targets]", function () {
			const targets = String($(this).attr("data-highlight-targets") || "")
				.split(",")
				.map((s) => s.trim())
				.filter(Boolean);
			$root.find(".sme-sum-kpi--linked-hl").removeClass("sme-sum-kpi--linked-hl");
			targets.forEach((id) => {
				$root.find(`.sme-sum-kpi[data-highlight-id="${id}"]`).addClass("sme-sum-kpi--linked-hl");
			});
		});
		$root.on("mouseleave.smeSumHl", "[data-highlight-targets]", function () {
			$root.find(".sme-sum-kpi--linked-hl").removeClass("sme-sum-kpi--linked-hl");
		});

		$root.on("click.smeSumVisit", "[data-visit-metric]", function (e) {
			e.preventDefault();
			e.stopPropagation();
			const metric = $(this).attr("data-visit-metric");
			if (!metric) return;
			const staff = me.resolve_visit_staff($(this).attr("data-visit-staff"));
			const cardLabel =
				$(this).attr("data-card-label") ||
				$(this).find(".sme-sum-kpi__label").first().text().trim() ||
				"";
			const cardCount = $(this).attr("data-card-count") || "";
			const ctx = me.get_filters();
			if (!ctx.from_date || !ctx.to_date) {
				frappe.msgprint(__("Please select Visit From Date and Visit To Date."));
				return;
			}
			if (!frappe.tif_customization || !frappe.tif_customization.open_visit_drilldown) {
				frappe.msgprint(__("Drill-down module is still loading. Please refresh the page."));
				return;
			}
			const useYtd = $(this).attr("data-use-ytd");
			const outcomeFy = $(this).attr("data-outcome-fy");
			const from_date = outcomeFy
				? (me.data && me.data.outcome_fy_from) || ctx.from_date
				: useYtd && me.data && me.data.ytd_from
					? me.data.ytd_from
					: ctx.from_date;
			const to_date = outcomeFy
				? (me.data && me.data.outcome_fy_to) || ctx.to_date
				: ctx.to_date;
			// When an SME is selected, never broaden to supervisor/org roster.
			const supervisor = staff
				? ""
				: ctx.supervisor ||
					(me.data && me.data.supervisor) ||
					(me.supervisor && me.supervisor.get_value && me.supervisor.get_value()) ||
					"";
			frappe.tif_customization.open_visit_drilldown({
				sme_kpi: frappe.tif_customization.sme_kpi_drilldown_flag(metric),
				from_date,
				to_date,
				staff,
				supervisor: String(supervisor || "").trim(),
				metric,
				province: ctx.province || "",
				city: ctx.city || "",
				submitted_only: ctx.submitted_only || 1,
				// Roster-wide only when no SME and no supervisor filter on the page.
				sme_roster: staff || supervisor ? 0 : 1,
				client_build: frappe.tif_customization.SME_REPORT_CLIENT_BUILD,
				hideUnapproved: true,
				cardLabel,
				cardCount,
				onImported: () => me.load_data(),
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
			const cardLabel =
				$(this).attr("data-card-label") ||
				$(this).find(".sme-sum-kpi__label").first().text().trim() ||
				"";
			const cardCount = $(this).attr("data-card-count") || "";
			me._pending_card_title = { label: cardLabel, count: cardCount };
			if (kind === "expenses") me.show_expense_detail();
			else if (kind === "sme_count") me.show_sme_list();
			else if (kind === "supervisor_list") me.show_supervisor_list();
			else if (kind === "field_emp_summary") me.show_field_emp_summary();
			else if (kind === "school_visit_officers") me.show_school_visits_by_officer();
			else if (kind === "active_school_by_staff") me.show_active_schools_by_staff();
			else if (kind === "total_schools_by_province") me.show_total_schools_by_province();
			else if (kind === "schools_monthly") me.show_schools_monthly_breakup();
			else if (kind === "sme_onsite_sessions") me.show_sme_onsite_sessions();
			else if (kind === "sme_onsite_participants") me.show_sme_onsite_sessions(true);
		});

		$root.on("click.smeSumExpense", "[data-expense-detail]", function (e) {
			e.preventDefault();
			e.stopPropagation();
			me.show_expense_detail($(this).attr("data-expense-staff") || "");
		});
	}

	card_dialog_title(fallbackLabel, fallbackCount) {
		const pending = this._pending_card_title || {};
		this._pending_card_title = null;
		const label = pending.label || fallbackLabel || __("Details");
		let count = pending.count != null && pending.count !== "" ? pending.count : fallbackCount;
		// Prefer computed total when DOM count is missing/unparseable (e.g. old HTML fmt).
		if (fallbackCount != null && cint(count) === 0 && cint(fallbackCount) > 0) {
			count = fallbackCount;
		}
		if (frappe.tif_customization && frappe.tif_customization.drilldown_title) {
			return frappe.tif_customization.drilldown_title(label, count);
		}
		return __("{0}: {1}", [label, cint(count || 0)]);
	}

	show_sme_onsite_sessions(withParticipants = false) {
		const data = this.data || {};
		const allSessions = ((data.outcome_fy || {}).workshop_conducted || {}).sessions || [];
		const sessions = withParticipants ? allSessions.filter((s) => cint(s.participants) > 0) : allSessions;
		const weight = (s) => (withParticipants ? cint(s.participants) : 1);
		const total = sessions.reduce((sum, s) => sum + weight(s), 0);
		const esc = (v) => frappe.utils.escape_html(v || "—");
		const cols = [
			["date", __("Date")],
			["sme", __("SME")],
			["topic", __("Topic")],
			["city", __("City")],
			["department", __("Department")],
			withParticipants ? ["participants", __("Participants")] : ["status", __("Status")],
		];
		const peopleCols = [
			["name", __("Participant")],
			["contact", __("Contact")],
			["institute", __("Institute")],
		];
		const table = (head, rows) => `
			<div class="table-responsive" style="max-height:420px;overflow:auto;">
				<table class="table table-bordered table-hover" style="font-size:12px;margin:0;">
					<thead><tr>${head
						.map(
							([key, label]) =>
								`<th${key === "participants" ? ' class="text-right"' : ""}>${label}</th>`
						)
						.join("")}</tr></thead>
					<tbody>${rows}</tbody>
				</table>
			</div>`;

		const counts = {};
		sessions.forEach((s) => (counts[s.sme] = (counts[s.sme] || 0) + weight(s)));
		const summary = Object.entries(counts)
			.sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
			.map(
				([name, n]) =>
					`<button class="btn btn-xs btn-default" data-sme="${esc(name)}" style="margin:0 6px 6px 0;">${esc(
						name
					)} <strong>${n}</strong></button>`
			)
			.join("");

		const cell = (s, key) => {
			if (key === "date") {
				const day = esc(frappe.datetime.str_to_user(s.date));
				return `<td style="white-space:nowrap;">${
					s.url ? `<a href="${esc(s.url)}" target="_blank">${day}</a>` : day
				}</td>`;
			}
			if (key === "participants") {
				return `<td class="text-right"><a href="#" data-session="${esc(s.name)}">${cint(
					s.participants
				).toLocaleString()}</a></td>`;
			}
			return `<td>${esc(s[key])}</td>`;
		};
		const emptyText = withParticipants
			? __("No participants recorded for onsite SME sessions in this period")
			: __("No onsite sessions by SMEs in this period");
		const body = sessions.length
			? sessions
					.map(
						(s) =>
							`<tr data-sme="${esc(s.sme)}">${cols.map(([key]) => cell(s, key)).join("")}</tr>`
					)
					.join("")
			: `<tr><td colspan="${cols.length}" class="text-muted text-center">${emptyText}</td></tr>`;

		const intro = withParticipants
			? __(
					"Participants of onsite SME sessions, counted as on the Teacher Training Dashboard. {0} of {1} sessions have attendance recorded. Click a number to see the participants.",
					[sessions.length, allSessions.length]
				)
			: __(
					"Onsite sessions from the Teacher Training Dashboard where the trainer is an SME or supervisor. Cancelled sessions are excluded."
				);

		this._pending_card_title = {
			label: (this._pending_card_title && this._pending_card_title.label) || "",
			count: total,
		};
		const title = this.card_dialog_title(
			withParticipants ? __("Onsite Workshop Participants") : __("Workshop Conducted through SME (Onsite)"),
			total
		);
		let openSession = null;
		const d = new frappe.ui.Dialog({
			title,
			size: "extra-large",
			fields: [{ fieldtype: "HTML", fieldname: "html" }],
			primary_action_label: __("Close"),
			primary_action: () => d.hide(),
			secondary_action_label: __("Export Excel"),
			secondary_action: () => {
				if (!(frappe.tif_customization && frappe.tif_customization.export_rows_excel)) return;
				const range = `${data.outcome_fy_from}-${data.outcome_fy_to}`;
				if (openSession) {
					frappe.tif_customization.export_rows_excel(
						`sme-onsite-participants-${openSession.name}`,
						peopleCols.map(([, label]) => label),
						(openSession.attendees || []).map((p) => peopleCols.map(([key]) => p[key] || ""))
					);
					return;
				}
				frappe.tif_customization.export_rows_excel(
					`${withParticipants ? "sme-onsite-participants" : "sme-onsite-sessions"}-${range}`,
					[__("Session"), ...cols.map(([, label]) => label), __("Province")],
					sessions.map((s) => [s.name, ...cols.map(([key]) => s[key] || ""), s.province || ""])
				);
			},
		});
		const $wrap = d.fields_dict.html.$wrapper;
		let selected = "";
		const applyFilter = () => {
			$wrap.find("button[data-sme]").each(function () {
				const on = $(this).attr("data-sme") === selected;
				$(this).toggleClass("btn-primary", on).toggleClass("btn-default", !on);
			});
			$wrap.find("tr[data-sme]").each(function () {
				$(this).toggle(!selected || $(this).attr("data-sme") === selected);
			});
		};
		const showSessions = () => {
			openSession = null;
			d.set_title(title);
			$wrap.html(`
				<p class="text-muted" style="font-size:12px;margin-bottom:10px;">
					${intro}
					<br>${__("Period")}: <strong>${esc(data.outcome_fy_label)}</strong>
				</p>
				<div style="margin-bottom:6px;">${summary}</div>
				${table(cols, body)}
			`);
			applyFilter();
		};
		const showPeople = (s) => {
			openSession = s;
			const people = s.attendees || [];
			d.set_title(this.card_dialog_title(s.topic || s.name, cint(s.participants)));
			const rows = people.length
				? people
						.map((p) => `<tr>${peopleCols.map(([key]) => `<td>${esc(p[key])}</td>`).join("")}</tr>`)
						.join("")
				: `<tr><td colspan="${peopleCols.length}" class="text-muted text-center">${__(
						"This session records {0} participants without names.",
						[cint(s.participants)]
					)}</td></tr>`;
			$wrap.html(`
				<p style="font-size:12px;margin-bottom:10px;">
					<a href="#" data-back="1">${__("← Sessions")}</a>
					&nbsp;·&nbsp; ${esc(s.sme)} &nbsp;·&nbsp; ${esc(frappe.datetime.str_to_user(s.date))}
					&nbsp;·&nbsp; ${esc(s.city)}
				</p>
				${table(peopleCols, rows)}
			`);
		};
		$wrap.on("click", "button[data-sme]", function () {
			const name = $(this).attr("data-sme");
			selected = selected === name ? "" : name;
			applyFilter();
		});
		$wrap.on("click", "a[data-session]", function (e) {
			e.preventDefault();
			const s = sessions.find((row) => row.name === $(this).attr("data-session"));
			if (s) showPeople(s);
		});
		$wrap.on("click", "a[data-back]", (e) => {
			e.preventDefault();
			showSessions();
		});
		showSessions();
		d.show();
	}

	show_total_schools_by_province() {
		const data = this.data || {};
		const f = this.get_filters();
		const from_date = data.outcome_fy_from || f.from_date;
		const to_date = data.outcome_fy_to || f.to_date;
		if (!from_date || !to_date) {
			frappe.msgprint(__("Please select Visit From Date and Visit To Date."));
			return;
		}
		frappe.call({
			method: "tif_customization.tif_customization.api.visit_drilldown_report.get_total_schools_by_province",
			args: {
				filters: {
					from_date,
					to_date,
					province: f.province || "",
					city: f.city || "",
					staff: f.staff || f.employee || "",
					supervisor: f.staff || f.employee ? "" : f.supervisor || data.supervisor || "",
					sme_roster: f.staff || f.employee || f.supervisor || data.supervisor ? 0 : 1,
					submitted_only: f.submitted_only || 1,
				},
			},
			freeze: true,
			freeze_message: __("Loading province counts..."),
			callback: (r) => {
				const res = r.message || {};
				const rows = res.rows || [];
				const totals = res.totals || {};
				const body = rows.length
					? rows
							.map(
								(row) => `<tr>
					<td>${frappe.utils.escape_html(row.province || "—")}</td>
					<td class="text-right">${this.fmt(row.active)}</td>
					<td class="text-right">${this.fmt(row.active_new)}</td>
					<td class="text-right">${this.fmt(row.model_0)}</td>
					<td class="text-right"><strong>${this.fmt(row.total)}</strong></td>
				</tr>`
							)
							.join("")
					: `<tr><td colspan="5" class="text-muted text-center">${__(
							"No schools found"
						)}</td></tr>`;
				const exportProvince = () => {
					const headers = [
						__("Province"),
						__("Active Schools"),
						__("Active New Schools"),
						__("Model 0"),
						__("Total Schools"),
					];
					const exportRows = rows.map((row) => [
						row.province || "",
						row.active || 0,
						row.active_new || 0,
						row.model_0 || 0,
						row.total || 0,
					]);
					if (rows.length) {
						exportRows.push([
							__("All provinces"),
							totals.active || 0,
							totals.active_new || 0,
							totals.model_0 || 0,
							totals.total || 0,
						]);
					}
					if (frappe.tif_customization && frappe.tif_customization.export_rows_excel) {
						frappe.tif_customization.export_rows_excel(
							`total-schools-by-province-${from_date}-${to_date}`,
							headers,
							exportRows
						);
					}
				};
				// Prefer API total so dialog title matches footer (not a stale card sum).
				this._pending_card_title = {
					label: (this._pending_card_title && this._pending_card_title.label) || __("Total Schools"),
					count: (totals && totals.total) || 0,
				};
				const d = new frappe.ui.Dialog({
					title: this.card_dialog_title(
						__("Total Schools by Province"),
						(totals && totals.total) || rows.length
					),
					size: "extra-large",
					fields: [{ fieldtype: "HTML", fieldname: "html" }],
					primary_action_label: __("Close"),
					primary_action: () => d.hide(),
					secondary_action_label: __("Export Excel"),
					secondary_action: () => exportProvince(),
				});
				d.$wrapper.find(".modal-dialog").css({ "max-width": "720px" });
				d.fields_dict.html.$wrapper.html(`
					<p class="text-muted" style="font-size:12px;margin-bottom:10px;">
						${__(
							"Active = schools with a program (excludes new in this period). Active New = new registrations only. Total = Active + Active New + Model 0."
						)}
					</p>
					<div class="table-responsive" style="max-height:420px;overflow:auto;">
						<table class="table table-bordered table-hover" style="font-size:12px;margin:0;">
							<thead>
								<tr>
									<th>${__("Province")}</th>
									<th class="text-right">${__("Active Schools")}</th>
									<th class="text-right">${__("Active New Schools")}</th>
									<th class="text-right">${__("Model 0")}</th>
									<th class="text-right">${__("Total Schools")}</th>
								</tr>
							</thead>
							<tbody>${body}</tbody>
							${
								rows.length
									? `<tfoot><tr>
								<th>${__("All provinces")}</th>
								<th class="text-right">${this.fmt(totals.active)}</th>
								<th class="text-right">${this.fmt(totals.active_new)}</th>
								<th class="text-right">${this.fmt(totals.model_0)}</th>
								<th class="text-right">${this.fmt(totals.total)}</th>
							</tr></tfoot>`
									: ""
							}
						</table>
					</div>
				`);
				d.show();
			},
		});
	}

	show_schools_monthly_breakup() {
		const data = this.data || {};
		const cached = data.schools_monthly || {};
		const renderDialog = (res) => {
			const rows = res.rows || [];
			const totals = res.totals || {};
			const body = rows.length
				? rows
						.map(
							(row) => `<tr>
					<td>${frappe.utils.escape_html(row.month_label || row.month || "—")}</td>
					<td class="text-right"><strong>${this.fmt(row.number_of_school)}</strong></td>
					<td class="text-right">${this.fmt(row.active)}</td>
					<td class="text-right">${this.fmt(row.active_new)}</td>
					<td class="text-right">${this.fmt(row.model_0)}</td>
					<td class="text-right">${this.fmt(row.total)}</td>
				</tr>`
						)
						.join("")
				: `<tr><td colspan="6" class="text-muted text-center">${__(
						"No monthly school data"
					)}</td></tr>`;
			const exportMonthly = () => {
				const headers = [
					__("Month"),
					__("Number of School"),
					__("Active Schools"),
					__("Active New Schools"),
					__("Model 0"),
					__("Total Schools"),
				];
				const exportRows = rows.map((row) => [
					row.month_label || row.month || "",
					row.number_of_school || 0,
					row.active || 0,
					row.active_new || 0,
					row.model_0 || 0,
					row.total || 0,
				]);
				if (rows.length) {
					exportRows.push([
						__("Total"),
						totals.number_of_school || 0,
						totals.active || 0,
						totals.active_new || 0,
						totals.model_0 || 0,
						totals.total || 0,
					]);
				}
				if (frappe.tif_customization && frappe.tif_customization.export_rows_excel) {
					frappe.tif_customization.export_rows_excel(
						`schools-monthly-${res.from_date || ""}-${res.to_date || ""}`,
						headers,
						exportRows
					);
				}
			};
			this._pending_card_title = {
				label: __("Number of School — Monthly Breakup"),
				count: totals.number_of_school || 0,
			};
			const d = new frappe.ui.Dialog({
				title: this.card_dialog_title(
					__("Number of School — Monthly Breakup"),
					totals.number_of_school || 0
				),
				size: "extra-large",
				fields: [{ fieldtype: "HTML", fieldname: "html" }],
				primary_action_label: __("Close"),
				primary_action: () => d.hide(),
				secondary_action_label: __("Export Excel"),
				secondary_action: () => exportMonthly(),
			});
			d.fields_dict.html.$wrapper.html(`
				<p class="text-muted" style="font-size:12px;margin-bottom:10px;">
					${__(
						"Number of School = unique schools in Marketing visits + unique schools in Monitoring (M&E) visits in that month. Total Schools = Active + Active New + Model 0 (no double-count within the month)."
					)}
					<br>${__("Period")}: <strong>${frappe.utils.escape_html(
						frappe.datetime.str_to_user(res.from_date || "")
					)} – ${frappe.utils.escape_html(frappe.datetime.str_to_user(res.to_date || ""))}</strong>
				</p>
				<div class="table-responsive" style="max-height:420px;overflow:auto;">
					<table class="table table-bordered table-hover" style="font-size:12px;margin:0;">
						<thead>
							<tr>
								<th>${__("Month")}</th>
								<th class="text-right">${__("Number of School")}</th>
								<th class="text-right">${__("Active Schools")}</th>
								<th class="text-right">${__("Active New")}</th>
								<th class="text-right">${__("Model 0")}</th>
								<th class="text-right">${__("Total Schools")}</th>
							</tr>
						</thead>
						<tbody>${body}</tbody>
						${
							rows.length
								? `<tfoot><tr>
							<th>${__("Total")}</th>
							<th class="text-right">${this.fmt(totals.number_of_school)}</th>
							<th class="text-right">${this.fmt(totals.active)}</th>
							<th class="text-right">${this.fmt(totals.active_new)}</th>
							<th class="text-right">${this.fmt(totals.model_0)}</th>
							<th class="text-right">${this.fmt(totals.total)}</th>
						</tr></tfoot>`
								: ""
						}
					</table>
				</div>
			`);
			d.show();
		};

		if ((cached.rows || []).length) {
			renderDialog(cached);
			return;
		}
		const f = this.get_filters();
		const from_date = f.from_date;
		const to_date = f.to_date;
		if (!from_date || !to_date) {
			frappe.msgprint(__("Please select Visit From Date and Visit To Date."));
			return;
		}
		frappe.call({
			method:
				"tif_customization.tif_customization.api.visit_drilldown_report.get_schools_monthly_breakup",
			args: {
				filters: {
					from_date,
					to_date,
					province: f.province || "",
					city: f.city || "",
					staff: f.staff || f.employee || "",
					supervisor: f.staff || f.employee ? "" : f.supervisor || data.supervisor || "",
					submitted_only: f.submitted_only || 1,
				},
			},
			freeze: true,
			freeze_message: __("Loading monthly school breakup…"),
			callback: (r) => renderDialog(r.message || {}),
		});
	}

	show_active_schools_by_staff() {
		const data = this.data || {};
		const fyLabel = data.outcome_fy_label || __("1 July to date");
		// Outcomes card = fiscal YTD (1 July→today), same as sibling outcome cards.
		const cardTotal = cint(
			(
				(data.outcome_fy || {}).new_schools_ytd ||
				(data.outcome_fy || {}).new_schools ||
				{}
			).actual
		);
		const rows = [...(data.rows || [])]
			.map((r) => ({
				name: r.employee_name || r.user_id || r.employee || "",
				count: cint(r.outcome_new_schools),
				staff: r.user_id || r.employee_name || r.employee || "",
				model_school_a: cint(r.outcome_model_school_a),
				model_school_b: cint(r.outcome_model_school_b),
				model_school_c: cint(r.outcome_model_school_c),
			}))
			.filter((r) => r.count > 0)
			.sort((a, b) => b.count - a.count);
		const staffSum = rows.reduce((s, r) => s + r.count, 0);
		const models = [
			["model_school_a", __("Model A")],
			["model_school_b", __("Model B")],
			["model_school_c", __("Model C")],
		];
		const body = rows.length
			? rows
					.map(
						(r) => `<tr>
				<td>${frappe.utils.escape_html(r.name)}</td>
				<td class="num text-right sme-click" data-visit-metric="new_schools" data-visit-staff="${frappe.utils.escape_html(
					r.staff
				)}" data-outcome-fy="1">${this.fmt(r.count)}</td>
				${models
					.map(
						([key]) =>
							`<td class="num text-right sme-click" data-sme-kpi="1" data-visit-metric="${key}" data-visit-staff="${frappe.utils.escape_html(
								r.staff
							)}" data-outcome-fy="1">${this.fmt(r[key])}</td>`
					)
					.join("")}
			</tr>`
					)
					.join("")
			: `<tr><td colspan="5" class="text-muted text-center">${__("No registered schools in this period")}</td></tr>`;
		const overlap = Math.max(0, staffSum - cardTotal);
		const overlapNote =
			staffSum > cardTotal
				? `<div style="font-size:12px;margin:0 0 12px;padding:8px 10px;background:#fff7ed;border:1px solid #fed7aa;border-radius:6px;color:#9a3412;">
					<strong>${__("Not a bug.")}</strong>
					${__(
						"ERP card = {0} unique schools (each school counted once). Excel SUM of this staff column = {1}. Difference {2} = same school registered by more than one officer (counted once in ERP, twice/more in Excel)."
					)
						.replace("{0}", this.fmt(cardTotal))
						.replace("{1}", this.fmt(staffSum))
						.replace("{2}", this.fmt(overlap))}
				</div>`
				: "";
		this._pending_card_title = {
			label:
				(this._pending_card_title && this._pending_card_title.label) ||
				__("New Active Registered School"),
			count: cardTotal,
		};
		const d = new frappe.ui.Dialog({
			title: this.card_dialog_title(__("New Active Registered School"), cardTotal),
			size: "large",
			fields: [{ fieldtype: "HTML", fieldname: "html" }],
			primary_action_label: __("Close"),
			primary_action: () => d.hide(),
		});
		d.fields_dict.html.$wrapper.html(`
			<p style="font-size:13px;margin-bottom:8px;">
				<strong>${__("Unique schools (ERP)")}: ${this.fmt(cardTotal)}</strong>
				 · ${frappe.utils.escape_html(fyLabel)}
				<br>
				<span class="text-muted">${__("Excel / staff column sum")}: <strong>${this.fmt(
					staffSum
				)}</strong></span>
			</p>
			${overlapNote}
			<div class="table-responsive" style="max-height:420px;overflow:auto;">
				<table class="table table-bordered table-hover" style="font-size:12px;margin:0;">
					<thead><tr><th>${__("Field Staff")}</th><th class="text-right">${__("Schools")}</th>${models
						.map(([, label]) => `<th class="text-right">${label}</th>`)
						.join("")}</tr></thead>
					<tbody>${body}</tbody>
					<tfoot><tr>
						<th>${__("Sum of staff column (Excel)")}</th>
						<th class="text-right">${this.fmt(staffSum)}</th>
						${models
							.map(([key]) => `<th class="text-right">${this.fmt(rows.reduce((s, r) => s + r[key], 0))}</th>`)
							.join("")}
					</tr>
					<tr>
						<th>${__("Unique schools (ERP card)")}</th>
						<th class="text-right">${this.fmt(cardTotal)}</th>
						${models
							.map(([key]) => `<th class="text-right">${this.fmt(((data.outcome_fy || {})[key] || {}).actual)}</th>`)
							.join("")}
					</tr></tfoot>
				</table>
			</div>
		`);
		if (frappe.tif_customization && frappe.tif_customization.bind_clickable_numbers) {
			frappe.tif_customization.bind_clickable_numbers(d.$wrapper, () => {
				const f = this.get_filters();
				return {
					...f,
					from_date: data.outcome_fy_from || f.from_date,
					to_date: data.outcome_fy_to || f.to_date,
				};
			});
		}
		d.show();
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
			title: this.card_dialog_title(__("Field Supervisors"), stats.total || rows.length),
			size: "large",
			fields: [{ fieldtype: "HTML", fieldname: "html" }],
			primary_action_label: __("Close"),
			primary_action: () => d.hide(),
		});
		d.fields_dict.html.$wrapper.html(`
			<p class="text-muted" style="font-size:12px;margin-bottom:10px;">
				${__(
					"Field supervisors are SMEs who manage other SMEs (Field Supervisor link on SME). Example: Hammad Saleem → Field Supervisor: M. Adnan Munir."
				)}
				<br>
				${__("Supervisors")}: <strong>${this.fmt(stats.total || rows.length)}</strong>
				&nbsp;·&nbsp;
				${__("SMEs under them")}: <strong>${this.fmt(stats.total_field_officers || 0)}</strong>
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
							<th class="text-right">${__("SMEs")}</th>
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

	field_emp_with_visits(data) {
		const rows = (data && data.rows) || [];
		return rows.filter(
			(r) => cint(r.followup) > 0 || cint(r.marketing) > 0 || cint(r.me) > 0,
		).length;
	}

	show_field_emp_summary() {
		const data = this.data || {};
		const rows = [...(data.rows || [])]
			.map((r) => {
				const marketing = cint(r.marketing);
				const followup = cint(r.followup);
				const monitoring = this.me_visits(r);
				return {
					...r,
					marketing_count: marketing,
					followup_count: followup,
					monitoring_count: monitoring,
					total_count: marketing + followup + monitoring,
				};
			})
			.filter((r) => r.total_count > 0)
			.sort(
				(a, b) =>
					b.total_count - a.total_count ||
					String(a.employee_name || "").localeCompare(String(b.employee_name || "")),
			);

		const sumTotal = rows.reduce((a, r) => a + r.total_count, 0);
		const sumMarketing = rows.reduce((a, r) => a + r.marketing_count, 0);
		const sumMon = rows.reduce((a, r) => a + r.monitoring_count, 0);
		const sumFollow = rows.reduce((a, r) => a + r.followup_count, 0);

		const body = rows.length
			? rows
					.map((r) => {
						const staff = r.user_id || r.employee_name || r.employee || "";
						return `<tr>
				<td style="min-width:160px;position:sticky;left:0;background:#fff;z-index:1;">
					<a href="#" class="sme-officer-link" data-officer-key="${frappe.utils.escape_html(
						r.employee || staff,
					)}">${frappe.utils.escape_html(r.label || r.employee_name || "")}</a>
				</td>
				<td class="num sme-click" data-visit-metric="school_visits" data-visit-staff="${frappe.utils.escape_html(
					staff,
				)}" title="${__("Total = Marketing + Follow up + Monitoring")}"><strong>${this.fmt(
					r.total_count,
				)}</strong></td>
				<td class="num sme-click" data-visit-metric="marketing" data-visit-staff="${frappe.utils.escape_html(
					staff,
				)}">${this.fmt(r.marketing_count)}</td>
				<td class="num sme-click" data-visit-metric="followup" data-visit-staff="${frappe.utils.escape_html(
					staff,
				)}">${this.fmt(r.followup_count)}</td>
				<td class="num sme-click" data-visit-metric="monitoring" data-visit-staff="${frappe.utils.escape_html(
					staff,
				)}">${this.fmt(r.monitoring_count)}</td>
			</tr>`;
					})
					.join("")
			: `<tr><td colspan="5" class="text-muted text-center">${__("No field employee visits in this period")}</td></tr>`;

		const d = new frappe.ui.Dialog({
			title: this.card_dialog_title(__("SME Summary"), rows.length),
			size: "extra-large",
			fields: [{ fieldtype: "HTML", fieldname: "html" }],
			primary_action_label: __("Close"),
			primary_action: () => d.hide(),
		});
		d.fields_dict.html.$wrapper.html(`
			<p class="text-muted" style="font-size:12px;margin-bottom:10px;">
				${__("Visit Date")}: ${frappe.utils.escape_html(frappe.datetime.str_to_user(data.from_date || ""))}
				– ${frappe.utils.escape_html(frappe.datetime.str_to_user(data.to_date || ""))}
				&nbsp;·&nbsp; ${__("SMEs")}: <strong>${rows.length}</strong>
			</p>
			<div style="display:flex;flex-wrap:wrap;gap:10px;margin-bottom:12px;">
				<div style="border:1px solid #e2e8f0;border-radius:8px;padding:8px 12px;min-width:110px;">
					<div style="font-size:11px;color:#64748b;">${__("Total")}</div>
					<div style="font-size:18px;font-weight:700;">${this.fmt(sumTotal)}</div>
					<div style="font-size:10px;color:#94a3b8;">${__("Marketing · Follow up · Monitoring")}</div>
				</div>
				<div style="border:1px solid #e2e8f0;border-radius:8px;padding:8px 12px;min-width:110px;">
					<div style="font-size:11px;color:#64748b;">${__("Marketing")}</div>
					<div style="font-size:18px;font-weight:700;">${this.fmt(sumMarketing)}</div>
				</div>
				<div style="border:1px solid #e2e8f0;border-radius:8px;padding:8px 12px;min-width:110px;">
					<div style="font-size:11px;color:#64748b;">${__("Follow up")}</div>
					<div style="font-size:18px;font-weight:700;">${this.fmt(sumFollow)}</div>
				</div>
				<div style="border:1px solid #e2e8f0;border-radius:8px;padding:8px 12px;min-width:110px;">
					<div style="font-size:11px;color:#64748b;">${__("Monitoring")}</div>
					<div style="font-size:18px;font-weight:700;">${this.fmt(sumMon)}</div>
				</div>
			</div>
			<p class="text-muted" style="font-size:12px;margin-bottom:10px;">
				${__("SME-wise Total, Marketing, Follow up and Monitoring. Click a name for full KPI detail, or a number for documents.")}
			</p>
			<style>
				.sme-field-emp-table th,
				.sme-field-emp-table td.num{
					text-align:center !important;
				}
			</style>
			<div class="table-responsive" style="max-height:420px;overflow:auto;">
				<table class="table table-bordered table-hover sme-field-emp-table" style="font-size:12px;margin:0;min-width:560px;">
					<thead>
						<tr>
							<th style="text-align:center !important;position:sticky;left:0;background:#f8fafc;z-index:2;">${__("SME")}</th>
							<th style="text-align:center !important;">${__("Total")}</th>
							<th style="text-align:center !important;">${__("Marketing")}</th>
							<th style="text-align:center !important;">${__("Follow up")}</th>
							<th style="text-align:center !important;">${__("Monitoring")}</th>
						</tr>
					</thead>
					<tbody>${body}</tbody>
					<tfoot>
						<tr>
							<th style="text-align:center !important;position:sticky;left:0;background:#f8fafc;">${__("Total")}</th>
							<th style="text-align:center !important;">${this.fmt(sumTotal)}</th>
							<th style="text-align:center !important;">${this.fmt(sumMarketing)}</th>
							<th style="text-align:center !important;">${this.fmt(sumFollow)}</th>
							<th style="text-align:center !important;">${this.fmt(sumMon)}</th>
						</tr>
					</tfoot>
				</table>
			</div>
		`);
		d.$wrapper.on("click", ".sme-officer-link", (e) => {
			e.preventDefault();
			const key = $(e.currentTarget).attr("data-officer-key");
			if (key) this.show_officer_kpi_detail(key);
		});
		if (frappe.tif_customization && frappe.tif_customization.bind_clickable_numbers) {
			frappe.tif_customization.bind_clickable_numbers(d.$wrapper, () => this.get_filters());
		}
		d.show();
	}

	show_school_visits_by_officer() {
		const ctx = this.get_filters();
		if (!ctx.from_date || !ctx.to_date) {
			frappe.msgprint(__("Please select Visit From Date and Visit To Date."));
			return;
		}
		frappe.call({
			method:
				"tif_customization.tif_customization.page.sme_summary_report_copy.sme_summary_report_copy.get_followup_schools_by_officer",
			args: { filters: ctx },
			freeze: true,
			freeze_message: __("Loading school visits…"),
			callback: (r) => {
				const detail = r.message || {};
				const officers = detail.officers || [];
				this._followup_schools = officers;
				const body = officers.length
					? officers
							.map((o) => {
								const key = frappe.utils.escape_html(o.key || "");
								return `<tr>
							<td>${frappe.utils.escape_html(o.label || o.employee_name || "")}</td>
							<td class="text-right">${this.fmt(o.marketing_schools)}</td>
							<td class="text-right">${this.fmt(o.me_schools)}</td>
							<td class="text-right">
								<a href="#" class="sme-officer-school-count" data-officer-key="${key}" title="${__(
									"Click for school details",
								)}">${this.fmt(o.school_count)}</a>
							</td>
							<td class="text-right">${this.fmt(o.visit_count)}</td>
						</tr>`;
							})
							.join("")
					: `<tr><td colspan="5" class="text-muted text-center">${__("No school visits in this period")}</td></tr>`;
				// Unique across all SMEs (a school visited by two SMEs counts once), same as the card.
				const sumSchools =
					detail.number_of_school != null
						? cint(detail.number_of_school)
						: officers.reduce((a, o) => a + cint(o.school_count), 0);
				const sumVisits = officers.reduce((a, o) => a + cint(o.visit_count), 0);
				const d = new frappe.ui.Dialog({
					title: this.card_dialog_title(__("Number of School Visit"), sumVisits),
					size: "large",
					fields: [{ fieldtype: "HTML", fieldname: "html" }],
					primary_action_label: __("Close"),
					primary_action: () => d.hide(),
				});
				d.fields_dict.html.$wrapper.html(`
					<p class="text-muted" style="font-size:12px;margin-bottom:10px;">
						${__("Visit Date")}: ${frappe.utils.escape_html(frappe.datetime.str_to_user(detail.from_date || ""))}
						– ${frappe.utils.escape_html(frappe.datetime.str_to_user(detail.to_date || ""))}
						<br>${__("Number of School = unique schools in Marketing Visits + unique schools in Monitoring Visits (M&E). Each SME row counts the schools that SME visited; the total counts each school once across all SMEs. Click a count for school details. A school name visited more than once is highlighted.")}
					</p>
					<div class="table-responsive" style="max-height:420px;overflow:auto;">
						<table class="table table-bordered table-hover" style="font-size:12px;margin:0;">
							<thead>
								<tr>
									<th>${__("SME")}</th>
									<th class="text-right">${__("Marketing schools")}</th>
									<th class="text-right">${__("M&E schools")}</th>
									<th class="text-right">${__("Schools")}</th>
									<th class="text-right">${__("Visits")}</th>
								</tr>
							</thead>
							<tbody>${body}</tbody>
							<tfoot>
								<tr>
									<th>${__("Total (unique)")}</th>
									<th class="text-right">${this.fmt(detail.unique_marketing_schools)}</th>
									<th class="text-right">${this.fmt(detail.unique_me_schools)}</th>
									<th class="text-right">${this.fmt(sumSchools)}</th>
									<th class="text-right">${this.fmt(sumVisits)}</th>
								</tr>
							</tfoot>
						</table>
					</div>
				`);
				d.$wrapper.on("click", ".sme-officer-school-count", (e) => {
					e.preventDefault();
					const key = $(e.currentTarget).attr("data-officer-key");
					if (key) this.show_officer_followup_schools(key);
				});
				d.show();
			},
		});
	}

	show_officer_followup_schools(officerKey) {
		const key = String(officerKey || "").trim();
		const officer = (this._followup_schools || []).find((o) => String(o.key || "") === key);
		if (!officer) {
			frappe.msgprint(__("No school visits found for this SME."));
			return;
		}
		const schools = officer.schools || [];
		const dupBadge = `<span style="display:inline-block;margin-left:6px;padding:1px 6px;border:1px solid #b45309;border-radius:999px;background:#fffbeb;color:#92400e;font-size:11px;font-weight:700;white-space:nowrap;">${__(
			"Duplicate",
		)}</span>`;
		const body = schools.length
			? schools
					.map((s) => {
						const highlight = cint(s.duplicate)
							? "background:#fef3c7;font-weight:700;"
							: "";
						const visits = (s.visits || [])
							.map((v) => {
								const date = v.visit_date
									? frappe.datetime.str_to_user(v.visit_date)
									: "—";
								const remarksHtml =
									frappe.tif_customization && frappe.tif_customization.format_visit_remarks
										? frappe.tif_customization.format_visit_remarks(v.remarks)
										: frappe.utils.escape_html((v.remarks || "").trim() || "—");
								return `<div style="margin-bottom:4px;">
									<a href="${frappe.utils.escape_html(v.url || "#")}" target="_blank">${frappe.utils.escape_html(
										v.name || "",
									)}</a>
									<span class="text-muted"> · ${frappe.utils.escape_html(date)}</span>
									${
										(v.remarks || "").trim()
											? `<div class="text-muted" style="white-space:normal;">${remarksHtml}</div>`
											: ""
									}
								</div>`;
							})
							.join("");
						const schoolName = String(s.school || "").trim();
						const schoolCell =
							frappe.tif_customization && frappe.tif_customization.school_link_html
								? frappe.tif_customization.school_link_html(
										schoolName,
										cint(s.duplicate) ? dupBadge : ""
								  )
								: `${frappe.utils.escape_html(schoolName || "—")}${
										cint(s.duplicate) ? dupBadge : ""
								  }`;
						const kindTag = s.kind
							? `<span style="display:inline-block;margin-left:6px;padding:1px 6px;border-radius:999px;font-size:10.5px;font-weight:700;${
									s.kind === "me" ? "background:#ede9fe;color:#6d28d9;" : "background:#ccfbf1;color:#0f766e;"
							  }">${s.kind === "me" ? __("M&E") : __("Marketing")}</span>`
							: "";
						return `<tr style="${highlight}">
							<td>${schoolCell}${kindTag}</td>
							<td>${frappe.utils.escape_html(s.province || "—")}</td>
							<td>${frappe.utils.escape_html(s.area || "—")}</td>
							<td class="text-right">${this.fmt(s.visit_count)}</td>
							<td>${visits || "—"}</td>
						</tr>`;
					})
					.join("")
			: `<tr><td colspan="5" class="text-muted text-center">${__("No schools")}</td></tr>`;
		const d = new frappe.ui.Dialog({
			title: __("{0} — Schools", [officer.employee_name || officer.label || ""]),
			size: "extra-large",
			fields: [{ fieldtype: "HTML", fieldname: "html" }],
			primary_action_label: __("Close"),
			primary_action: () => d.hide(),
		});
		d.fields_dict.html.$wrapper.html(`
			<p class="text-muted" style="font-size:12px;margin-bottom:10px;">
				${__("Schools")}: <strong>${this.fmt(officer.school_count)}</strong>
				&nbsp;·&nbsp; ${__("Visits")}: <strong>${this.fmt(officer.visit_count)}</strong>
				<br>${__("Click a school name to open the School record. A school name that appears more than once is highlighted.")}
			</p>
			<div class="table-responsive" style="max-height:460px;overflow:auto;">
				<table class="table table-bordered" style="font-size:12px;margin:0;">
					<thead>
						<tr>
							<th>${__("School")}</th>
							<th>${__("Province")}</th>
							<th>${__("Area")}</th>
							<th class="text-right">${__("Visits")}</th>
							<th>${__("Visit Summary")}</th>
						</tr>
					</thead>
					<tbody>${body}</tbody>
				</table>
			</div>
		`);
		d.$wrapper.on("click", ".tif-open-school", (e) => {
			e.preventDefault();
			e.stopPropagation();
			const school = $(e.currentTarget).attr("data-school");
			if (!school) return;
			if (frappe.tif_customization.open_school_document) {
				frappe.tif_customization.open_school_document(school);
			} else if (frappe.tif_customization.open_school_visits_dialog) {
				frappe.tif_customization.open_school_visits_dialog(school);
			}
		});
		d.show();
	}

	show_sme_list() {
		const data = this.data || {};
		const rows = [...(data.rows || [])]
			.map((r) => {
				const neu = cint(r.new);
				const followup = cint(r.followup);
				const monitoring = this.me_visits(r);
				return {
					...r,
					school_total: neu + followup + monitoring,
					new_count: neu,
					followup_count: followup,
					monitoring_count: monitoring,
				};
			})
			.sort(
				(a, b) =>
					b.school_total - a.school_total ||
					String(a.employee_name || "").localeCompare(String(b.employee_name || "")),
			);
		const body = rows.length
			? rows
					.map(
						(r) => `<tr>
				<td>${frappe.utils.escape_html(r.label || r.employee_name || "")}</td>
				<td>${frappe.utils.escape_html(r.employment_type || "—")}</td>
				<td>${frappe.utils.escape_html(r.province || "—")}</td>
				<td>${frappe.utils.escape_html(r.city || "—")}</td>
				<td>${frappe.utils.escape_html(r.area || "—")}</td>
			</tr>`,
					)
					.join("")
			: `<tr><td colspan="5" class="text-muted text-center">${__("No SMEs found")}</td></tr>`;

		const sumSchools = rows.reduce((a, r) => a + r.school_total, 0);
		const d = new frappe.ui.Dialog({
			title: this.card_dialog_title(__("SMEs in Report"), rows.length),
			size: "extra-large",
			fields: [{ fieldtype: "HTML", fieldname: "html" }],
			primary_action_label: __("Close"),
			primary_action: () => d.hide(),
		});
		d.fields_dict.html.$wrapper.html(`
			<p class="text-muted" style="font-size:12px;margin-bottom:10px;">
				${__("Visit Date")}: ${frappe.utils.escape_html(frappe.datetime.str_to_user(data.from_date || ""))}
				– ${frappe.utils.escape_html(frappe.datetime.str_to_user(data.to_date || ""))}
				&nbsp;·&nbsp; ${__("SMEs")}: <strong>${rows.length}</strong>
				&nbsp;·&nbsp; ${__("Total school visits")}: <strong>${this.fmt(sumSchools)}</strong>
				<br>${__("Province / City / Area from SME document.")}
			</p>
			<div class="table-responsive" style="max-height:420px;overflow:auto;">
				<table class="table table-bordered" style="font-size:12px;margin:0;">
					<thead>
						<tr>
							<th>${__("Name of SME")}</th>
							<th>${__("Employee Type")}</th>
							<th>${__("Province")}</th>
							<th>${__("City")}</th>
							<th>${__("Area")}</th>
						</tr>
					</thead>
					<tbody>${body}</tbody>
				</table>
			</div>
		`);
		d.show();
	}

	show_officer_school_detail(officerKey) {
		const data = this.data || {};
		const key = String(officerKey || "").trim();
		const row = (data.rows || []).find(
			(r) =>
				String(r.employee || "") === key ||
				String(r.user_id || "") === key ||
				String(r.employee_name || "") === key,
		);
		if (!row) {
			frappe.msgprint(__("No row found for this SME."));
			return;
		}
		const staff = row.user_id || row.employee_name || row.employee || "";
		const neu = cint(row.new);
		const followup = cint(row.followup);
		const monitoring = this.me_visits(row);
		const total = neu + followup + monitoring;
		const filters = this.get_filters();

		frappe.call({
			method: "tif_customization.tif_customization.api.visit_drilldown_report.get_visit_drilldown",
			args: {
				filters: {
					from_date: filters.from_date,
					to_date: filters.to_date,
					staff,
					supervisor: filters.supervisor || (this.data && this.data.supervisor) || "",
					metric: "school_visits",
					submitted_only: filters.submitted_only || 1,
				},
				metric: "school_visits",
				staff,
			},
			freeze: true,
			freeze_message: __("Loading school visits…"),
			callback: (r) => {
				const detail = r.message || {};
				const visits = detail.rows || [];
				const schoolBadge = (label) =>
					`<span style="display:inline-block;margin-left:6px;padding:1px 6px;border:1px solid #dc2626;border-radius:999px;background:#fef2f2;color:#b91c1c;font-size:11px;font-weight:700;white-space:nowrap;">${label}</span>`;
				const schoolCell = (school, _unapproved, missing) => {
					// Do not show Un Approved on this report; keep missing-school hint only.
					const raw = String(school || "").trim();
					const badge = missing ? schoolBadge(__("School Detail Missing")) : "";
					const label = frappe.utils.escape_html(raw || "—");
					if (!raw || raw === __("— No school name —")) return `${label}${badge}`;
					return `<a href="#" class="tif-open-school" data-school="${frappe.utils.escape_html(
						raw
					)}" style="font-weight:600;color:#0f766e;text-decoration:underline;">${label}</a>${badge}`;
				};
				const bySchool = {};
				visits.forEach((v) => {
					const school = (v.school || "").trim() || __("— No school name —");
					const province = (v.province || "").trim();
					const area = (v.area || "").trim();
					const key = `${school}||${province}||${area}`;
					if (!bySchool[key]) {
						bySchool[key] = {
							school,
							province,
							area,
							total: 0,
							new: 0,
							monitoring: 0,
							followup: 0,
							unapproved: 0,
							missing: 0,
							rows: [],
						};
					}
					bySchool[key].total += 1;
					if (cint(v.school_unapproved)) bySchool[key].unapproved = 1;
					if (cint(v.school_missing)) bySchool[key].missing = 1;
					bySchool[key].rows.push(v);
					const t = String(v.type || "");
					const cat = String(v.category || "");
					if (t === "M&E") bySchool[key].monitoring += 1;
					else if (cat === "New" || t === "Registration of New Schools") bySchool[key].new += 1;
					else bySchool[key].followup += 1;
				});
				const schoolRows = Object.values(bySchool).sort((a, b) => b.total - a.total || a.school.localeCompare(b.school));
				const sumSchool = schoolRows.reduce(
					(a, s) => {
						a.total += cint(s.total);
						a.new += cint(s.new);
						a.monitoring += cint(s.monitoring);
						a.followup += cint(s.followup);
						return a;
					},
					{ total: 0, new: 0, monitoring: 0, followup: 0 },
				);
				const schoolBody = schoolRows.length
					? schoolRows
							.map(
								(s) => `<tr>
						<td>${schoolCell(s.school, s.unapproved, s.missing)}</td>
						<td>${frappe.utils.escape_html(s.province || "—")}</td>
						<td>${frappe.utils.escape_html(s.area || "—")}</td>
						<td class="num">${this.fmt(s.total)}</td>
						<td class="num">${this.fmt(s.new)}</td>
						<td class="num">${this.fmt(s.followup)}</td>
						<td class="num">${this.fmt(s.monitoring)}</td>
					</tr>`,
							)
							.join("")
					: `<tr><td colspan="7" class="text-muted text-center">${__("No school visits")}</td></tr>`;

				const visitColCount =
					frappe.tif_customization && frappe.tif_customization.visit_detail_headers
						? frappe.tif_customization.visit_detail_headers().length
						: 7;
				const visitBody = visits.length
					? visits
							.map((v) =>
								frappe.tif_customization && frappe.tif_customization.render_visit_detail_row
									? frappe.tif_customization.render_visit_detail_row(v, {
											hideUnapproved: true,
										})
									: `<tr>
						<td><a href="${frappe.utils.escape_html(v.url)}">${frappe.utils.escape_html(v.name)}</a></td>
						<td>${frappe.utils.escape_html(v.visit_date || "")}</td>
						<td>${frappe.utils.escape_html(v.type_label || v.type || "")}</td>
						<td>${schoolCell(v.school, cint(v.school_unapproved), cint(v.school_missing))}</td>
						<td>${frappe.utils.escape_html(v.officer || "")}</td>
						<td>${frappe.utils.escape_html(v.category || "")}</td>
						<td style="max-width:320px;white-space:normal;">${frappe.utils.escape_html(v.remarks || "—")}</td>
					</tr>`
							)
							.join("")
					: `<tr><td colspan="${visitColCount}" class="text-muted text-center">${__("No documents")}</td></tr>`;

				const d = new frappe.ui.Dialog({
					title: __("School visits — {0}", [row.label || row.employee_name || ""]),
					size: "extra-large",
					fields: [{ fieldtype: "HTML", fieldname: "html" }],
					primary_action_label: __("Close"),
					primary_action: () => d.hide(),
				});
				d.fields_dict.html.$wrapper.html(`
					<p class="text-muted" style="font-size:12px;margin-bottom:10px;">
						${__("Total school visits")}: <strong>${this.fmt(total)}</strong>
						&nbsp;·&nbsp; ${__("New")}: <strong>${this.fmt(neu)}</strong>
						&nbsp;·&nbsp; ${__("Follow up")}: <strong>${this.fmt(followup)}</strong>
						&nbsp;·&nbsp; ${__("Monitoring")}: <strong>${this.fmt(monitoring)}</strong>
						&nbsp;·&nbsp; ${__("Distinct schools")}: <strong>${schoolRows.length}</strong>
						${
							row.province
								? `&nbsp;·&nbsp; ${__("Province")}: <strong>${frappe.utils.escape_html(row.province)}</strong>`
								: ""
						}
						${
							row.area
								? `&nbsp;·&nbsp; ${__("Area")}: <strong>${frappe.utils.escape_html(row.area)}</strong>`
								: ""
						}
					</p>
					<div class="sme-visit-metric-kpis" style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:12px;align-items:stretch;">
						<button type="button" class="btn btn-default sme-open-metric sme-visit-kpi-chip" data-metric="school_visits">
							<span class="sme-visit-kpi-label">${__("All")}</span>
							<span class="sme-visit-kpi-count">${this.fmt(total)}</span>
						</button>
						<button type="button" class="btn btn-default sme-open-metric sme-visit-kpi-chip" data-metric="new">
							<span class="sme-visit-kpi-label">${__("New")}</span>
							<span class="sme-visit-kpi-count">${this.fmt(neu)}</span>
						</button>
						<button type="button" class="btn btn-default sme-open-metric sme-visit-kpi-chip" data-metric="followup">
							<span class="sme-visit-kpi-label">${__("Follow up")}</span>
							<span class="sme-visit-kpi-count">${this.fmt(followup)}</span>
						</button>
						<button type="button" class="btn btn-default sme-open-metric sme-visit-kpi-chip" data-metric="monitoring">
							<span class="sme-visit-kpi-label">${__("Monitoring")}</span>
							<span class="sme-visit-kpi-count">${this.fmt(monitoring)}</span>
						</button>
					</div>
					<style>
						.sme-visit-kpi-chip{
							display:inline-flex !important;
							flex-direction:row !important;
							align-items:center !important;
							justify-content:center !important;
							gap:6px;
							white-space:nowrap !important;
							min-width:auto !important;
							width:auto !important;
							max-width:none !important;
							height:auto !important;
							padding:8px 14px !important;
							border-radius:10px !important;
							font-size:12px !important;
							line-height:1.2 !important;
							flex:0 0 auto;
						}
						.sme-visit-kpi-label{font-weight:600;color:#475569;}
						.sme-visit-kpi-count{
							display:inline-block;
							min-width:1.6em;
							padding:2px 8px;
							border-radius:999px;
							background:#e2e8f0;
							color:#0f172a;
							font-weight:700;
							text-align:center;
						}
					</style>
					<h5 style="margin:8px 0;">${__("School-wise count")}</h5>
					<div class="table-responsive" style="max-height:220px;overflow:auto;margin-bottom:14px;">
						<table class="table table-bordered table-hover" style="font-size:12px;margin:0;">
							<thead>
								<tr>
									<th>${__("School")}</th>
									<th>${__("Province")}</th>
									<th>${__("Area")}</th>
									<th class="text-right">${__("Total")}</th>
									<th class="text-right">${__("New")}</th>
									<th class="text-right">${__("Follow up")}</th>
									<th class="text-right">${__("Monitoring")}</th>
								</tr>
							</thead>
							<tbody>${schoolBody}</tbody>
							<tfoot>
								<tr>
									<th>${__("Total")}</th>
									<th></th>
									<th></th>
									<th class="text-right">${this.fmt(sumSchool.total)}</th>
									<th class="text-right">${this.fmt(sumSchool.new)}</th>
									<th class="text-right">${this.fmt(sumSchool.followup)}</th>
									<th class="text-right">${this.fmt(sumSchool.monitoring)}</th>
								</tr>
							</tfoot>
						</table>
					</div>
					<h5 style="margin:8px 0;">${__("Visit documents")}</h5>
					<p class="text-muted" style="font-size:12px;margin:0 0 8px;">${__(
						"Click a Document No to open that Field Visit. Click a school name to open the School record (visits, representatives, books & programs)."
					)}</p>
					<div class="table-responsive" style="max-height:240px;overflow:auto;">
						<table class="table table-bordered table-hover" style="font-size:12px;margin:0;">
							<thead>${
								frappe.tif_customization && frappe.tif_customization.render_visit_detail_thead
									? frappe.tif_customization.render_visit_detail_thead()
									: `<tr>
									<th>${__("Document No")}</th>
									<th>${__("Visit Date")}</th>
									<th>${__("Type / Task")}</th>
									<th>${__("School / Venue")}</th>
									<th>${__("SME")}</th>
									<th>${__("Category")}</th>
									<th>${__("Visit Summary")}</th>
								</tr>`
							}</thead>
							<tbody>${visitBody}</tbody>
						</table>
					</div>
				`);
				d.$wrapper.on("click", ".tif-visit-photo-card, .visit-photo", (e) => {
					e.preventDefault();
					const name = $(e.currentTarget).attr("data-visit");
					const row = (visits || []).find((r) => r.name === name);
					if (row && frappe.tif_customization.show_visit_photo_dialog) {
						frappe.tif_customization.show_visit_photo_dialog(row);
					}
				});
				d.$wrapper.on("click", ".sme-open-metric", (e) => {
					e.preventDefault();
					const $btn = $(e.currentTarget);
					const metric = $btn.attr("data-metric");
					if (!metric || !frappe.tif_customization.open_visit_drilldown) return;
					const cardLabel = $btn.find(".sme-visit-kpi-label").text().trim() || metric;
					const cardCount = $btn.find(".sme-visit-kpi-count").text().trim() || "";
					frappe.tif_customization.open_visit_drilldown({
						sme_kpi: frappe.tif_customization.sme_kpi_drilldown_flag(metric),
						from_date: filters.from_date,
						to_date: filters.to_date,
						staff,
						supervisor: filters.supervisor || (this.data && this.data.supervisor) || "",
						metric,
						province: filters.province || "",
						city: filters.city || "",
						submitted_only: filters.submitted_only || 1,
						client_build: frappe.tif_customization.SME_REPORT_CLIENT_BUILD,
						hideUnapproved: true,
						cardLabel,
						cardCount,
					});
				});
				d.$wrapper.on("click", ".tif-open-school", (e) => {
					e.preventDefault();
					e.stopPropagation();
					const school = $(e.currentTarget).attr("data-school");
					if (!school) return;
					if (frappe.tif_customization.open_school_document) {
						frappe.tif_customization.open_school_document(school);
					} else if (frappe.tif_customization.open_school_visits_dialog) {
						frappe.tif_customization.open_school_visits_dialog(school);
					}
				});
				d.show();
			},
		});
	}

	officer_kpi_rows(row, data) {
		const staff = row.user_id || row.employee_name || row.employee || "";
		const marketing = cint(row.marketing != null && row.marketing !== "" ? row.marketing : row.new);
		const followup = cint(row.followup);
		const monitoring = this.me_visits(row);
		const totalVisits = marketing + followup + monitoring;

		// One clear set — no duplicate New/Total cards across Overview + Activity.
		const items = [
			{
				group: __("Overview"),
				label: __("Total School Visits"),
				value: totalVisits,
				metric: "school_visits",
				hint: __("Marketing + Follow up + Monitoring"),
			},
			{
				group: __("Overview"),
				label: __("Working Days"),
				value: row.working_days != null ? row.working_days : data.working_days,
				hint: frappe.utils.escape_html(row.working_days_note || "") || __("Working days in Visit From–To."),
			},
			{
				group: __("Overview"),
				label: __("Visited Days"),
				value: row.visited_days,
				metric: "visited_days",
				hint: __(
					"Distinct calendar days with any Field Visit for this SME (school visits + meetings + M&E, etc.). Can be higher than Present Days if visits were filed without full attendance."
				),
			},
			{
				group: __("Overview"),
				label: __("Present Days"),
				value: row.present_days,
				display: this.fmt_days(row.present_days),
				hint: __(
					"Attendance days with check-in and check-out (not absent). Same rule as Individual Attendance Sheet."
				),
			},
			{
				group: __("Activity (period)"),
				label: __("Marketing Visit"),
				value: marketing,
				metric: "marketing",
				hint: __("New marketing / registration visits"),
			},
			{
				group: __("Activity (period)"),
				label: __("Follow up Visit"),
				value: followup,
				metric: "followup",
			},
			{
				group: __("Activity (period)"),
				label: __("Monitoring Visit (M&E)"),
				value: monitoring,
				metric: "monitoring",
			},
			...this.activity_extra_columns(data).map((col) => ({
				group: __("Activity (period)"),
				label: col.label,
				value: col.key === "workshop" ? cint(row.workshop) : row[col.key],
				metric: col.metric || col.key,
			})),
			...this.outcome_ytd_columns(data).map((col) => {
				let label = col.label;
				if (col.metric === "workshop_registration") {
					label = __("Onsite Workshop Participants");
				} else if (col.metric === "online_participants") {
					label = __("Online Workshop Participants");
				}
				return {
					group: __("Outcomes (1 July to date)"),
					label,
					value: row[col.key],
					metric: col.metric,
					useYtd: true,
				};
			}),
		];
		return items.map((item) => ({ ...item, staff }));
	}

	show_officer_kpi_detail(officerKey) {
		const data = this.data || {};
		const key = String(officerKey || "").trim();
		const row = (data.rows || []).find(
			(r) =>
				String(r.employee || "") === key ||
				String(r.user_id || "") === key ||
				String(r.employee_name || "") === key,
		);
		if (!row) {
			frappe.msgprint(__("No KPI row found for this SME."));
			return;
		}
		const staff = row.user_id || row.employee_name || row.employee || "";
		const items = this.officer_kpi_rows(row, data);
		const groups = [];
		const byGroup = {};
		items.forEach((item) => {
			const title = item.group || __("KPI");
			if (!byGroup[title]) {
				byGroup[title] = [];
				groups.push({ title, cards: byGroup[title] });
			}
			const shown = item.display != null ? item.display : this.fmt(item.value);
			byGroup[title].push({
				label: item.label,
				value: shown,
				count: item.value,
				style: this.kpi_style_for_metric(item.metric, item.group),
				metric: item.metric || "",
				staff,
				useYtd: !!item.useYtd,
				hint: item.hint || (item.metric ? __("Click to see Field Visits") : __("Period total")),
			});
		});

		const cardsHtml = `<div class="sme-sum-kpi-groups">${groups
			.map(
				(group, idx) => `
			${idx ? `<hr class="sme-sum-kpi-sep">` : ""}
			<div class="sme-sum-kpi-group">
				<div class="sme-sum-kpi-group__title">${frappe.utils.escape_html(group.title)}</div>
				<div class="sme-sum-kpis">${group.cards.map((c) => this.render_kpi_card(c)).join("")}</div>
			</div>`
			)
			.join("")}</div>`;

		const d = new frappe.ui.Dialog({
			title: row.label || row.employee_name || __("SME KPI"),
			size: "extra-large",
			fields: [{ fieldtype: "HTML", fieldname: "html" }],
			primary_action_label: __("Close"),
			primary_action: () => d.hide(),
		});
		d.fields_dict.html.$wrapper.html(`
			<p class="text-muted" style="font-size:12px;margin-bottom:10px;">
				${__("Visit Date")}: <strong>${frappe.utils.escape_html(frappe.datetime.str_to_user(data.from_date || ""))}
				– ${frappe.utils.escape_html(frappe.datetime.str_to_user(data.to_date || ""))}</strong>
				&nbsp;·&nbsp; ${__("Employee Type")}: <strong>${frappe.utils.escape_html(row.employment_type || "—")}</strong>
				&nbsp;·&nbsp; ${__("Type / Division")}: <strong>${frappe.utils.escape_html(row.division || row.region_label || "—")}</strong>
				&nbsp;·&nbsp; ${__("Earned")}: <strong>${this.fmt_score(row.earned_points)}</strong>
				&nbsp;·&nbsp; ${__("Activity %")}: <strong>${this.fmt_pct(row.percentage)}</strong>
				&nbsp;·&nbsp; ${__("Outcome %")}: <strong>${this.fmt_pct(row.outcome_pct)}</strong>
			</p>
			<p class="text-muted" style="font-size:12px;margin-bottom:10px;">
				${__("Click a visit card to open documents. Labels match the main report (Marketing → Follow up → Monitoring).")}
				<br>${__(
					"Visited Days = distinct Field Visit days. Present Days = attendance check-in + check-out. Working Days exclude weekly offs, holidays and approved leave."
				)}
			</p>
			<div style="max-height:70vh;overflow:auto;padding-right:4px;">
				${cardsHtml}
			</div>
		`);
		const me = this;
		d.$wrapper.off("click.smeOfficerKpi").on("click.smeOfficerKpi", "[data-visit-metric]", function (e) {
			e.preventDefault();
			e.stopPropagation();
			const metric = $(this).attr("data-visit-metric");
			if (!metric || !frappe.tif_customization || !frappe.tif_customization.open_visit_drilldown) return;
			const ctx = me.get_filters();
			const useYtd = $(this).attr("data-use-ytd");
			const from_date =
				useYtd && me.data && me.data.ytd_from ? me.data.ytd_from : ctx.from_date;
			const resolvedStaff =
				me.resolve_visit_staff($(this).attr("data-visit-staff") || staff);
			frappe.tif_customization.open_visit_drilldown({
				sme_kpi: frappe.tif_customization.sme_kpi_drilldown_flag(metric),
				from_date,
				to_date: ctx.to_date,
				staff: resolvedStaff,
				supervisor: resolvedStaff ? "" : ctx.supervisor || "",
				metric,
				province: ctx.province || "",
				city: ctx.city || "",
				submitted_only: ctx.submitted_only || 1,
				sme_roster: 0,
				client_build: frappe.tif_customization.SME_REPORT_CLIENT_BUILD,
				hideUnapproved: true,
				cardLabel:
					$(this).attr("data-card-label") ||
					$(this).find(".sme-sum-kpi__label").first().text().trim() ||
					"",
				cardCount: $(this).attr("data-card-count") || "",
			});
		});
		d.show();
	}

	show_expense_detail(staff) {
		const filters = this.get_filters();
		if (!filters.from_date || !filters.to_date) {
			frappe.msgprint(__("Please select Visit From Date and Visit To Date."));
			return;
		}
		if (staff) {
			filters.staff = staff;
			const isEmpId = ((this.data && this.data.rows) || []).some((r) => r.employee === staff);
			filters.employee = isEmpId ? staff : "";
		}
		const expenseBaseLabel = staff ? __("Expenses — {0}", [staff]) : __("Expenses");
		const d = new frappe.ui.Dialog({
			title: this.card_dialog_title(expenseBaseLabel, 0),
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
				"tif_customization.tif_customization.page.sme_summary_report_copy.sme_summary_report_copy.get_expense_drilldown",
			args: { filters },
			callback: (r) => {
				const payload = r.message || {};
				const rows = payload.rows || [];
				if (frappe.tif_customization && frappe.tif_customization.drilldown_title) {
					d.set_title(
						frappe.tif_customization.drilldown_title(expenseBaseLabel, rows.length)
					);
				}
				const colCount = 10;
				const fmtKm = (v) => (v == null || v === "" ? "—" : `${this.fmt_plain(v, 1)} km`);
				const fmtRate = (v) =>
					v == null || v === ""
						? "—"
						: frappe.format(v, { fieldtype: "Currency" }) + __("/km");
				const refLinks = (row) => {
					const names = (row.names && row.names.length ? row.names : row.name ? [row.name] : []).filter(
						Boolean,
					);
					if (!names.length) return "—";
					return names
						.map((n, i) => {
							const href =
								i === 0 && row.url
									? row.url
									: String(row.source || "").indexOf("Expense Claim") >= 0
										? `/app/expense-claim/${encodeURIComponent(n)}`
										: `/field-visit-easy?name=${encodeURIComponent(n)}`;
							return `<a href="${frappe.utils.escape_html(href)}">${frappe.utils.escape_html(n)}</a>`;
						})
						.join(", ");
				};
				const body = rows.length
					? rows
							.map(
								(row) => `<tr>
						<td>${frappe.utils.escape_html(row.source || "")}</td>
						<td>${refLinks(row)}</td>
						<td>${frappe.utils.escape_html(row.posting_date || "")}</td>
						<td>${frappe.utils.escape_html(row.employee_name || "")}</td>
						<td class="text-right">${fmtKm(row.km_on_docs)}</td>
						<td class="text-right">${fmtKm(row.km)}</td>
						<td>${frappe.utils.escape_html(row.km_source || "—")}</td>
						<td class="text-right">${fmtRate(row.rate)}</td>
						<td class="text-right">${frappe.format(row.amount || 0, { fieldtype: "Currency" })}</td>
						<td>${frappe.utils.escape_html(row.computation || row.status || "")}</td>
					</tr>`,
							)
							.join("")
					: `<tr><td colspan="${colCount}" class="text-muted text-center">${__("No recorded travel cost or expense claims in this period.")}</td></tr>`;

				d.fields_dict.html.$wrapper.html(`
					<div class="sme-sum-break" style="margin-bottom:10px;">
						<strong>${__("How this amount is computed")}</strong>
						<ul style="margin:6px 0 0;padding-left:18px;">
							<li>${__(
								"If Distance (KM) is entered on the Field Visit (Own Vehicle / Bike or Company Vehicle), amount = KM × Per Km for Fuel."
							)}</li>
							<li>${__(
								"If KM and Travel Cost are blank, that visit is not included in Expenses. Nothing is estimated."
							)}</li>
							<li>${__("Submitted Expense Claims in the same period are included at claimed amount.")}</li>
						</ul>
					</div>
					<div class="mb-2">
						${__("Lines")}: <strong>${payload.count || 0}</strong>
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
									<th class="text-right">${__("KM on document")}</th>
									<th class="text-right">${__("KM used")}</th>
									<th>${__("KM source")}</th>
									<th class="text-right">${__("Rate")}</th>
									<th class="text-right">${__("Amount")}</th>
									<th>${__("How computed")}</th>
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
				.sme-pts-cards{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:0 0 14px}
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
						<div class="sme-pts-card__hint">${row ? __("Average of yearly outcome targets from 1 July, including achievement above 100%") : __("Average of SMEs with a target, excluding former staff with no points")}</div>
					</div>
				</div>
				<p class="sme-pts-note">${__("Green rows earned points. The Visits row counts only Marketing, Follow up and Monitoring visits. A teachers training session held during an M&E visit also earns training points. Click an Actual number to open those Field Visits.")}</p>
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

	kpi_cells(src) {
		return [
			this.points_td(src.working_days, "total", src, this.fmt(src.working_days)),
			this.points_td(src.total_points, "total", src, this.fmt_score(src.total_points)),
			this.points_td(src.earned_points, "earned", src, this.fmt_score(src.earned_points)),
			this.points_td(src.activity_pct, "pct", src, this.fmt_pct(src.activity_pct)),
			this.points_td(src.outcome_pct, "pct", src, this.fmt_pct(src.outcome_pct)),
		].join("");
	}

	kpi_headers(data, attrs = "") {
		return [
			[__("Working Days"), __("Excludes each SME's weekly offs, holidays, approved leave and days outside employment")],
			[__("Total Points"), __("Working Days × daily target points")],
			[__("Total Earned Points"), __("Sum of actual activities × points each. Click for the breakdown")],
			[__("Activity %"), __("Total Earned Points ÷ Total Points × 100")],
			[__("Outcome %"), __("Average achievement of yearly outcome targets from 1 July, including achievement above 100%")],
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
		[
			["enrolment", "Enrolment"],
			["quiz", "Quiz"],
			["co_curricular", "Co-curricular"],
			["new_schools", "New Schools"],
			["workshop_registration", "Workshop Participants"],
			["volunteers", "Volunteers"],
			["model_school_a", "Model A"],
			["model_school_b", "Model B"],
		].forEach(([key, label]) => {
			if (key.startsWith("model_school")) {
				cols.push({ label: `Outcome: ${label}`, value: (r) => flt(r[`outcome_${key}`]) });
			}
			cols.push({ label: `Outcome target: ${label}`, value: (r) => flt(r[`outcome_${key}_target`]) });
		});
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
			"Employee Type",
			"Type / Division",
			"Province",
			"City",
			"Area",
			...this.activity_table_columns(this.data).map((c) => c.label),
			...this.outcome_subcolumns(this.data).map((c) => c.header || c.shortHeader),
			"Expenses",
			"Visited Days",
			"Present Days",
			"Working Days",
			"Daily Target Points",
			"Total Points",
			"Total Earned Points",
			"Activity %",
			"Outcome %",
			...extraCols.map((c) => c.label),
		];
		const lines = [headers.map((h) => this.csv_header(h)).join(",")];
		const csvRows = [...(this.data.rows || [])].sort(
			(a, b) => flt(b.percentage) - flt(a.percentage) || String(a.employee_name || "").localeCompare(String(b.employee_name || "")),
		);
		csvRows.forEach((r) => {
			lines.push(
				[
					`"${(r.label || "").replace(/"/g, '""')}"`,
					`"${(r.employment_type || "").replace(/"/g, '""')}"`,
					`"${(r.division || r.region_label || "").replace(/"/g, '""')}"`,
					`"${(r.province || "").replace(/"/g, '""')}"`,
					`"${(r.city || "").replace(/"/g, '""')}"`,
					`"${(r.area || "").replace(/"/g, '""')}"`,
					...this.activity_table_columns(this.data).map((c) =>
						c.value ? c.value(r) : r[c.key] || 0
					),
					...this.outcome_subcolumns(this.data).map((c) => r[c.key] || 0),
					r.expenses || 0,
					r.visited_days || 0,
					r.present_days || 0,
					r.working_days || 0,
					r.per_day_points || 0,
					r.total_points || 0,
					r.earned_points || 0,
					r.activity_pct || 0,
					r.outcome_pct || 0,
					...extraCols.map((c) => c.value(r)),
				].join(",")
			);
		});
		const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
		const url = URL.createObjectURL(blob);
		const a = document.createElement("a");
		a.href = url;
		a.download = `sme-summary-copy-${this.data.from_date}-${this.data.to_date}.csv`;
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
