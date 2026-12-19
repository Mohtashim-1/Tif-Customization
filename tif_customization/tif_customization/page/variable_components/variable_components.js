window.VC_DEPT_CHART_CSS = `
.vc-dept-chart { margin-top: 16px; padding: 12px 4px 4px; }
.vc-dept-chart__title { font-weight: 600; font-size: 12px; text-transform: uppercase; letter-spacing: .03em; color: var(--text-color); margin-bottom: 8px; }
.vc-dept-chart__legend { display: flex; flex-wrap: wrap; justify-content: center; gap: 6px 16px; margin-bottom: 14px; font-size: 13px; }
.vc-dept-chart__legend-item { display: inline-flex; align-items: center; gap: 6px; }
.vc-dept-chart__legend-item i { width: 12px; height: 12px; border-radius: 3px; display: inline-block; }
.vc-dept-chart__row, .vc-dept-chart__axis-row { display: flex; align-items: center; }
.vc-dept-chart__row { height: 34px; }
.vc-dept-chart__label { flex: 0 0 240px; padding-right: 12px; text-align: right; font-size: 13px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.vc-dept-chart__track { flex: 1; position: relative; display: flex; align-items: center; height: 100%;
	border-left: 1px solid var(--border-color);
	background-image: repeating-linear-gradient(to right, transparent 0, transparent calc(var(--vc-grid) - 1px), var(--border-color) calc(var(--vc-grid) - 1px), var(--border-color) var(--vc-grid)); }
.vc-dept-chart__seg { height: 26px; display: flex; align-items: center; justify-content: center; color: #fff; font-size: 12px; font-weight: 600; overflow: hidden; border-right: 1px solid rgba(255,255,255,.6); }
.vc-dept-chart__seg:last-of-type { border-radius: 0 3px 3px 0; }
.vc-dept-chart__total { padding-left: 6px; font-size: 12px; font-weight: 700; }
.vc-dept-chart__axis { flex: 1; position: relative; height: 22px; border-top: 1px solid var(--border-color); }
.vc-dept-chart__amount { flex: 0 0 150px; text-align: right; padding-left: 12px; font-size: 13px; font-weight: 600; white-space: nowrap; }
.vc-dept-chart__amount--total { padding-top: 4px; align-self: flex-start; border-top: 2px solid var(--border-color); }
.vc-dept-chart__row--head { height: 24px; font-size: 11px; font-weight: 600; text-transform: uppercase; color: var(--text-muted); }
.vc-dept-chart__row--head .vc-dept-chart__label, .vc-dept-chart__row--head .vc-dept-chart__amount { font-size: 11px; font-weight: 600; }
.vc-dept-chart__head-mid { flex: 1; padding-left: 4px; }
.vc-dept-chart__axis span { position: absolute; top: 4px; transform: translateX(-50%); font-size: 12px; color: var(--text-muted); }
`;
frappe.pages["variable-components"].on_page_load = function (wrapper) {
	frappe.require("/assets/tif_customization/css/variable_components.css");

	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Variable Components"),
		single_column: true,
	});

	// Always redefine so permission fixes apply after deploy (avoid stale class in desk session).
	window.VariableComponentsPage = class VariableComponentsPage {
		constructor(page) {
			this.page = page;
			this._data = null;
			this._include_special = false;
			this._dirty = new Set();
			this._values = {};
			this._payroll_selected = new Set();
			this._remove_selected = new Set();
			this._payment_dirty = false;
			this._bank_options = [];
			this.apex_loaded = false;
			this.charts = {};
		}

		make() {
			this.render_shell();
			this.bind_events();
			this.apply_roster_manage_ui();
			this.load_periods();
		}

			render_shell() {
				this.page.main.html(`
					<div class="vc-root">
						<div class="vc-toolbar">
							<div class="filter-field filter-field--period">
								<label>${__("Payroll Period")}</label>
								<div class="vc-period-row">
									<select class="form-control period-select"></select>
									<button type="button" class="btn btn-default btn-sm btn-new-period" title="${__("Create 26th–25th payroll period")}">
										<i class="fa fa-calendar-plus-o"></i>
									</button>
								</div>
							</div>
							<div class="filter-field">
								<label>${__("Company")}</label>
								<select class="form-control company-filter"></select>
							</div>
							<label class="d-flex align-items-center mb-2">
								<input type="checkbox" class="vc-include-special mr-2" autocomplete="off">
								${__("Include Special Education")}
							</label>
						</div>
						<div class="vc-roster-panel" style="display:none">
							<div class="vc-roster-panel__actions">
								<span class="vc-roster-status text-muted"></span>
								<button type="button" class="btn btn-primary btn-xs btn-load-period">
									<i class="fa fa-users"></i> ${__("Load active employees")}
								</button>
								<button type="button" class="btn btn-default btn-xs btn-add-employee">
									<i class="fa fa-plus"></i> ${__("Add employee")}
								</button>
								<button type="button" class="btn btn-default btn-xs btn-remove-selected">
									<i class="fa fa-trash"></i> ${__("Remove selected from sheet")}
								</button>
							</div>
						</div>
						<div class="vc-payroll-panel" style="display:none">
							<div class="vc-payroll-panel__status text-muted">${__("Payroll status loading…")}</div>
							<div class="vc-payroll-panel__selection">
								<span class="vc-payroll-count"></span>
								<button type="button" class="btn btn-xs btn-default btn-payroll-all">${__("Select all")}</button>
								<button type="button" class="btn btn-xs btn-default btn-payroll-none">${__("Select none")}</button>
							</div>
						</div>
						<div class="vc-payroll-register-summary-wrap">
							<div class="vc-payroll-register-summary"></div>
						</div>
						<div class="vc-sheet-wrap">
							<div class="vc-sheet-content"></div>
						</div>
						<div class="vc-payment-summary-wrap">
							<div class="vc-payment-summary"></div>
						</div>
					</div>
				`);

				this.$period = this.page.main.find(".period-select");
				this.$company = this.page.main.find(".company-filter");
				this.$sheet = this.page.main.find(".vc-sheet-content");
				this.$save_draft = this.page.main.find(".btn-save-draft");
				this.$submit_coo = this.page.main.find(".btn-submit-coo");
				this.$withdraw_coo = this.page.main.find(".btn-withdraw-coo");
				this.$approve_coo = this.page.main.find(".btn-approve-coo");
				this.$reject_coo = this.page.main.find(".btn-reject-coo");
				this.$finalize = this.page.main.find(".btn-finalize");
				this.$dirty_hint = this.page.main.find(".vc-dirty-hint");
				this.$period_status_badge = this.page.main.find(".vc-period-status-badge");
				this.$payroll_panel = this.page.main.find(".vc-payroll-panel");
				this.$payroll_status = this.page.main.find(".vc-payroll-panel__status");
				this.$payroll_count = this.page.main.find(".vc-payroll-count");
				this.$link_pe = this.page.main.find(".vc-link-payroll-entry");
				this.$payroll_register_summary = this.page.main.find(".vc-payroll-register-summary");
				this.$payment_summary = this.page.main.find(".vc-payment-summary");
				this.$roster_status = this.page.main.find(".vc-roster-status");
			}

			bind_events() {
				this.page.main.find(".vc-include-special").on("change", (event) => {
					this._include_special = event.target.checked;
					if (!this._data) return;
					this._apply_special_filter();
					this.update_payroll_panel();
					this.update_roster_panel();
				});
				this.page.main.find(".btn-reload").on("click", () => this.confirm_reload(() => this.load_sheet()));
				this.page.main.find(".btn-import-sheet").on("click", () => this.import_salary_sheet());
				this.page.main.find(".btn-load-period").on("click", () => {
					if (!this._can_manage_roster()) {
						this._roster_permission_alert();
						return;
					}
					this.load_active_employees(true);
				});
				this.page.main.find(".btn-add-employee").on("click", () => {
					if (!this._can_manage_roster()) {
						this._roster_permission_alert();
						return;
					}
					this.add_employee_dialog();
				});
				this.page.main.find(".btn-remove-selected").on("click", () => {
					if (!this._can_manage_roster()) {
						this._roster_permission_alert();
						return;
					}
					this.remove_selected_employees();
				});
				this.page.main.find(".btn-new-period").on("click", () => this.new_period_dialog());
				this.$save_draft.on("click", () => this.save_draft());
				this.$submit_coo.on("click", () => this.submit_for_coo_approval());
				this.$withdraw_coo.on("click", () => this.withdraw_coo_submission());
				this.$approve_coo.on("click", () => this.approve_coo_period());
				this.$reject_coo.on("click", () => this.reject_coo_period());
				this.$finalize.on("click", () => this.finalize_period());
				this.page.main.find(".btn-payroll-all").on("click", () => this.set_all_payroll_checkboxes(true));
				this.page.main.find(".btn-payroll-none").on("click", () => this.set_all_payroll_checkboxes(false));
				this.$period.on("change", () => this.confirm_reload(() => this.load_sheet()));
				this.$company.on("change", () => this.confirm_reload(() => this.load_sheet()));
			}

			import_salary_sheet() {
				if (
					!(
						frappe.user.has_role("System Manager") ||
						frappe.user.has_role("HR Manager") ||
						frappe.user.has_role("HR User") ||
						frappe.user.has_role("Accounts Manager")
					)
				) {
					frappe.msgprint(__("Only HR Manager / System Manager can import the salary sheet."));
					return;
				}
				const period = this.$period.val() || "";
				// period value is usually start|end
				const parts = String(period).split("|");
				let month = 7;
				let year = 2026;
				if (parts.length >= 2 && parts[1]) {
					const end = frappe.datetime.str_to_obj(parts[1]);
					if (end) {
						month = end.getMonth() + 1;
						year = end.getFullYear();
					}
				}
				const d = new frappe.ui.Dialog({
					title: __("Import Staff Salary Sheet"),
					fields: [
						{
							fieldtype: "HTML",
							options: `<p class="text-muted">${__(
								"Loads the Excel salary sheet into Variable Components for the selected 26–25 payroll month. HR can edit values here, then Submit for COO and Finalize (creates Payroll Entry + Salary Slips)."
							)}</p>`,
						},
						{
							fieldname: "payroll_month",
							label: __("Payroll Month"),
							fieldtype: "Int",
							default: month,
							reqd: 1,
						},
						{
							fieldname: "payroll_year",
							label: __("Payroll Year"),
							fieldtype: "Int",
							default: year,
							reqd: 1,
						},
						{
							fieldname: "file_url",
							label: __("Salary Sheet File"),
							fieldtype: "Attach",
							default: "/files/Salary Sheet 2026-2027.xlsx",
						},
						{
							fieldname: "sheet_names",
							label: __("Sheet names (comma-separated)"),
							fieldtype: "Data",
							default: "July 2026 increment, Sp Edu July 2026",
						},
					],
					primary_action_label: __("Import"),
					primary_action: (values) => {
						d.hide();
						frappe.call({
							method:
								"tif_customization.tif_customization.page.variable_components.import_salary_sheet.import_salary_sheet_to_variable_components",
							args: {
								payroll_month: values.payroll_month,
								payroll_year: values.payroll_year,
								company: this.$company.val(),
								file_url: values.file_url,
								sheet_names: values.sheet_names,
								force_roster: 0,
							},
							freeze: true,
							freeze_message: __("Importing salary sheet…"),
							callback: (r) => {
								const msg = (r.message && r.message.message) || __("Imported");
								const unmatched = (r.message && r.message.unmatched) || [];
								frappe.msgprint({
									title: __("Import complete"),
									indicator: "green",
									message:
										msg +
										(unmatched.length
											? `<br><br><b>${__("Unmatched")}:</b> ${frappe.utils.escape_html(
													unmatched.slice(0, 30).join(", ")
											  )}${unmatched.length > 30 ? "…" : ""}`
											: ""),
								});
								this.load_periods(() => this.load_sheet());
							},
						});
					},
				});
				d.show();
			}

			_vc_log(label, data) {
				const payload = data === undefined ? "" : data;
				console.log(`[Variable Components] ${label}`, payload);
			}

			_can_manage_roster() {
				const user = (frappe.session.user || "").toLowerCase();
				const allowedUsers = ["muhammad.yasir@tif.edu.pk", "muhammad.raza@tif.edu.pk"];
				if (allowedUsers.includes(user)) return true;
				if (
					frappe.user.has_role("System Manager") ||
					frappe.user.has_role("HR Manager") ||
					frappe.user.has_role("HR User") ||
					frappe.user.has_role("Accounts Manager")
				) {
					return true;
				}
				const roster = (this._data && this._data.roster) || {};
				if (Object.prototype.hasOwnProperty.call(roster, "can_manage")) {
					return !!roster.can_manage;
				}
				return false;
			}

			apply_roster_manage_ui() {
				const can_manage = this._can_manage_roster();
				this._vc_log("roster manage", {
					user: frappe.session.user,
					can_manage,
					server_flag: this._data?.roster?.can_manage,
				});
				this.page.main
					.find(".btn-load-period, .btn-add-employee, .btn-remove-selected")
					.toggle(true)
					.prop("disabled", !can_manage)
					.css("display", can_manage ? "" : "none");
				return can_manage;
			}

			_roster_permission_alert() {
				frappe.msgprint({
					title: __("Not allowed"),
					message: __(
						"Only HR User, HR Manager, System Manager, Accounts Manager, or authorized payroll users (Yasir / Raza) can add or remove employees.",
					),
					indicator: "red",
				});
			}

			confirm_reload(fn) {
				if (this._dirty.size) {
					frappe.confirm(__("Discard unsaved changes?"), () => {
						this._dirty.clear();
						fn();
					});
				} else {
					fn();
				}
			}

			load_periods(select_dates) {
				const company = this.$company.val() || frappe.defaults.get_user_default("Company");
				frappe.call({
					method: "tif_customization.tif_customization.page.variable_components.variable_components.get_period_options_for_variable",
					args: { company },
					callback: (r) => {
						const opts = r.message || [];
						this.$period.empty();
						if (!opts.length) {
							const t = frappe.datetime.get_today();
							opts.push({
								label: t.substring(0, 7),
								month: parseInt(t.substring(5, 7), 10),
								year: parseInt(t.substring(0, 4), 10),
								start_date: frappe.datetime.month_start(t),
								end_date: frappe.datetime.month_end(t),
							});
						}
						this._period_opts = opts;
						opts.forEach((o) => {
							const val = `${o.year}-${String(o.month).padStart(2, "0")}-${o.start_date}`;
							this.$period.append(
								`<option value="${val}" data-start="${o.start_date}" data-end="${o.end_date}">${frappe.utils.escape_html(o.label)}</option>`,
							);
						});
						if (select_dates) {
							const key = `${select_dates.start_date}`;
							const $match = this.$period.find(`option[data-start="${key}"]`);
							if ($match.length) $match.prop("selected", true);
						}
						this.load_companies();
					},
				});
			}

			new_period_dialog() {
				const self = this;
				const today = frappe.datetime.get_today();
				const y = parseInt(today.substring(0, 4), 10);
				const m = parseInt(today.substring(5, 7), 10);

				const d = new frappe.ui.Dialog({
					title: __("Create payroll period (26th cycle)"),
					fields: [
						{
							fieldtype: "Select",
							fieldname: "cycle_type",
							label: __("Cycle type"),
							options: [
								{ value: "tif_payroll_month", label: __("June payroll = 26 May – 25 Jun (TIF standard)") },
								{ value: "starts_on_26th", label: __("Period starts 26th of month (26 Jun – 25 Jul)") },
							],
							default: "tif_payroll_month",
							onchange: () => self._update_period_preview(d),
						},
						{
							fieldtype: "Int",
							fieldname: "year",
							label: __("Year"),
							default: y,
							reqd: 1,
							onchange: () => self._update_period_preview(d),
						},
						{
							fieldtype: "Select",
							fieldname: "month",
							label: __("Month"),
							options: [
								"1:January",
								"2:February",
								"3:March",
								"4:April",
								"5:May",
								"6:June",
								"7:July",
								"8:August",
								"9:September",
								"10:October",
								"11:November",
								"12:December",
							].map((x) => {
								const [v, l] = x.split(":");
								return { value: v, label: l };
							}),
							default: String(m),
							reqd: 1,
							onchange: () => self._update_period_preview(d),
						},
						{
							fieldtype: "HTML",
							fieldname: "preview",
						},
						{
							fieldtype: "Section Break",
							label: __("Or enter custom dates"),
						},
						{
							fieldtype: "Date",
							fieldname: "start_date",
							label: __("Start Date"),
						},
						{
							fieldtype: "Date",
							fieldname: "end_date",
							label: __("End Date"),
						},
					],
					primary_action_label: __("Create period"),
					primary_action(values) {
						const company = self.$company.val() || frappe.defaults.get_user_default("Company");
						const args = { company };
						if (values.start_date && values.end_date) {
							args.start_date = values.start_date;
							args.end_date = values.end_date;
						} else {
							args.year = values.year;
							args.month = values.month;
							args.cycle_type = values.cycle_type;
						}
						frappe.call({
							method: "tif_customization.tif_customization.page.variable_components.variable_components.create_variable_period",
							args,
							freeze: true,
							callback: (r) => {
								const msg = r.message || {};
								d.hide();
								frappe.show_alert({ message: msg.message || __("Created"), indicator: "green" }, 6);
								self.load_periods({
									start_date: msg.start_date,
									end_date: msg.end_date,
								});
							},
						});
					},
				});
				d.show();
				this._update_period_preview(d);
			}

			_update_period_preview(d) {
				const values = d.get_values();
				if (!values.year || !values.month) return;
				frappe.call({
					method: "tif_customization.tif_customization.page.variable_components.variable_components.get_tif_cycle_dates",
					args: {
						year: values.year,
						month: values.month,
						cycle_type: values.cycle_type || "tif_payroll_month",
					},
					callback: (r) => {
						const m = r.message || {};
						d.fields_dict.preview.$wrapper.html(
							`<p class="text-muted" style="margin:8px 0 0;font-size:12px">
								<strong>${__("Dates")}:</strong> ${frappe.utils.escape_html(m.label || "")}
							</p>`,
						);
						if (m.start_date) d.set_value("start_date", m.start_date);
						if (m.end_date) d.set_value("end_date", m.end_date);
					},
				});
			}

			load_companies() {
				frappe.call({
					method: "frappe.client.get_list",
					args: { doctype: "Company", fields: ["name"], order_by: "name" },
					callback: (r) => {
						this.$company.empty();
						(r.message || []).forEach((c) => {
							this.$company.append(
								`<option value="${frappe.utils.escape_html(c.name)}">${frappe.utils.escape_html(c.name)}</option>`,
							);
						});
						const def = frappe.defaults.get_user_default("Company");
						if (def) this.$company.val(def);
						this.load_sheet();
					},
				});
			}

			get_period_args() {
				const opt = this.$period.find(":selected");
				const start_date = opt.data("start");
				const end_date = opt.data("end");
				let month = 0;
				let year = 0;
				if (end_date) {
					const p = String(end_date).split("-");
					year = parseInt(p[0], 10);
					month = parseInt(p[1], 10);
				}
				return {
					month,
					year,
					company: this.$company.val(),
					start_date,
					end_date,
				};
			}

			load_sheet() {
				frappe.call({
					method: "tif_customization.tif_customization.page.variable_components.variable_components.get_variable_sheet_data",
					args: this.get_period_args(),
					freeze: true,
					freeze_message: __("Loading variable components sheet..."),
					callback: (r) => {
						this._data = r.message || {};
						this._dirty.clear();
						this._values = {};
						this._init_payroll_selection();
						this._bank_options = (r.message && r.message.bank_options) || [];
						this.render_sheet();
						this.update_save_state();
						this._payment_dirty = false;
						this.update_payroll_panel();
						this.update_roster_panel();
						this.update_period_status_badge();
						this.update_save_state();
					},
				});
			}

			load_apexcharts() {
				if (this.apex_loaded || window.ApexCharts) {
					this.apex_loaded = true;
					return Promise.resolve();
				}
				return new Promise((resolve, reject) => {
					const existing = document.querySelector('script[data-tif-apexcharts="1"]');
					if (existing) {
						existing.addEventListener("load", () => resolve());
						existing.addEventListener("error", () => reject());
						return;
					}
					const script = document.createElement("script");
					script.dataset.tifApexcharts = "1";
					script.src = "https://cdn.jsdelivr.net/npm/apexcharts@3.49.1";
					script.onload = () => {
						this.apex_loaded = true;
						resolve();
					};
					script.onerror = () => reject(new Error("Failed to load ApexCharts"));
					document.head.appendChild(script);
				});
			}

			_vc_stacked_employment_colors(seriesCount) {
				const base = [
					"#4f46e5",
					"#ea580c",
					"#059669",
					"#e11d48",
					"#7c3aed",
					"#0891b2",
					"#ca8a04",
					"#db2777",
					"#65a30d",
					"#0d9488",
					"#9333ea",
					"#b45309",
					"#be185d",
					"#1e40af",
				];
				const colors = [...base];
				while (colors.length < seriesCount) {
					colors.push(base[colors.length % base.length]);
				}
				return colors.slice(0, seriesCount);
			}

			_vc_ensure_chart(key, selector, options) {
				if (!window.ApexCharts) return null;
				if (this.charts[key]) return this.charts[key];
				const container = this.page.main.find(selector)[0];
				if (!container) return null;
				const chart = new ApexCharts(container, options);
				chart.render();
				this.charts[key] = chart;
				return chart;
			}

			_render_dept_employment_chart(data) {
				const labels = data.labels || [];
				const series = data.series || [];
				const chartHeight = Math.max(400, labels.length * 34);
				const colors = this._vc_stacked_employment_colors(series.length);
				const mode = frappe.boot?.sysdefaults?.theme === "dark" ? "dark" : "light";
				const xaxis = {
					categories: labels,
					labels: {
						trim: false,
						hideOverlappingLabels: false,
						maxHeight: 400,
						style: { fontSize: "11px" },
					},
				};
				const chart = this._vc_ensure_chart("dept_employment", "#vc-dept-employment-chart", {
					chart: {
						type: "bar",
						height: chartHeight,
						stacked: true,
						toolbar: { show: false },
						animations: {
							enabled: true,
							easing: "easeinout",
							speed: 700,
							animateGradually: { enabled: true, delay: 100 },
							dynamicAnimation: { enabled: true, speed: 400 },
						},
					},
					theme: { mode },
					colors,
					grid: { borderColor: "#e2e8f0", strokeDashArray: 4 },
					tooltip: { theme: mode, shared: true, intersect: false },
					noData: { text: __("No department data") },
					plotOptions: {
						bar: {
							horizontal: true,
							borderRadius: 3,
							barHeight: "72%",
							dataLabels: {
								total: { enabled: true, style: { fontSize: "11px", fontWeight: 700 } },
							},
						},
					},
					xaxis,
					series,
					dataLabels: {
						enabled: true,
						style: { fontSize: "10px", fontWeight: 600 },
						formatter: (val) => (val > 0 ? String(Math.round(val)) : ""),
					},
					legend: { position: "top", fontWeight: 500, fontSize: "11px" },
					yaxis: { labels: { maxWidth: 220 } },
				});
				if (chart) {
					chart.updateOptions(
						{
							chart: { height: chartHeight },
							colors,
							xaxis,
						},
						false,
						true,
					);
					chart.updateSeries(series, true);
				}
			}

			load_dept_employment_chart() {
				const company = this.$company.val() || frappe.defaults.get_user_default("Company");
				this.load_apexcharts()
					.then(() => {
						frappe.call({
							method:
								"tif_customization.tif_customization.page.variable_components.variable_components.get_department_employment_chart",
							args: { company },
							callback: (r) => {
								this._render_dept_employment_chart(r.message || { labels: [], series: [] });
							},
						});
					})
					.catch(() => {
						const el = this.page.main.find("#vc-dept-employment-chart")[0];
						if (el) {
							el.innerHTML = `<div class="text-muted" style="padding:12px">${__("Chart library failed to load")}</div>`;
						}
					});
			}

			update_roster_panel() {
				const roster = (this._data && this._data.roster) || {};
				const on_sheet = this.$sheet.find(".vc-emp-row").length;
				let msg = __("Period roster: {0} employee(s) on sheet", [on_sheet]);
				if (roster.auto_initialized) {
					msg += ` · ${__("auto-loaded on first open")}`;
				}

				const can_manage = this.apply_roster_manage_ui();
				if (!can_manage) {
					msg += ` · ${__("View only — cannot add/remove employees")}`;
				}
				this.$roster_status.text(msg);
			}

			load_active_employees(force) {
				frappe.call({
					method: "tif_customization.tif_customization.page.variable_components.variable_components.initialize_variable_period",
					args: { ...this.get_period_args(), force: force ? 1 : 0 },
					freeze: true,
					freeze_message: __("Loading active employees for this period…"),
					callback: (r) => {
						const m = r.message || {};
						frappe.show_alert({ message: m.message || __("Done"), indicator: "green" }, 6);
						this.load_sheet();
					},
				});
			}

			get_checked_employee_ids() {
				const ids = [];
				this.$sheet.find(".vc-payroll-cb:checked").each(function () {
					const emp = $(this).data("employee");
					if (emp) ids.push(emp);
				});
				this._vc_log("checked payroll employees", { count: ids.length, sample: ids.slice(0, 5) });
				return ids;
			}

			get_employees_to_remove_from_sheet() {
				const ids = [];
				this.$sheet.find(".vc-remove-cb:checked").each(function () {
					const emp = $(this).data("employee");
					if (emp) ids.push(emp);
				});
				this._vc_log("employees marked for removal (checked)", {
					count: ids.length,
					sample: ids.slice(0, 5),
				});
				return ids;
			}

			remove_selected_employees() {
				const employees = this.get_employees_to_remove_from_sheet();
				if (!employees.length) {
					frappe.show_alert({
						message: __(
							"Check the Remove column for employees you want off the sheet, then click Remove selected.",
						),
						indicator: "orange",
					});
					this._vc_log("remove blocked", "no employees checked in Remove column");
					return;
				}
				this._vc_log("remove confirm", employees);
				frappe.confirm(
					__("Remove {0} selected employee(s) from this period sheet? You can add them back later.", [
						employees.length,
					]),
					() => {
						frappe.call({
							method: "tif_customization.tif_customization.page.variable_components.variable_components.remove_employees_from_period",
							args: {
								...this.get_period_args(),
								employees: JSON.stringify(employees),
							},
							freeze: true,
							callback: (r) => {
								frappe.show_alert({
									message: (r.message && r.message.message) || __("Removed"),
									indicator: "green",
								});
								this.load_sheet();
							},
						});
					},
				);
			}

			add_employee_dialog() {
				const self = this;
				const period = this.get_period_args();
				const d = new frappe.ui.Dialog({
					title: __("Add employee to period"),
					fields: [
						{
							fieldtype: "Link",
							fieldname: "employee",
							label: __("Employee"),
							options: "Employee",
							reqd: 1,
							get_query: () => ({
								filters: {
									status: "Active",
									company: period.company,
								},
							}),
						},
					],
					primary_action_label: __("Add"),
					primary_action(values) {
						if (!values.employee) return;
						frappe.call({
							method: "tif_customization.tif_customization.page.variable_components.variable_components.add_employees_to_period",
							args: {
								...period,
								employees: JSON.stringify([values.employee]),
							},
							freeze: true,
							callback: (r) => {
								d.hide();
								frappe.show_alert({
									message: (r.message && r.message.message) || __("Added"),
									indicator: "green",
								});
								self.load_sheet();
							},
						});
					},
				});
				d.show();
			}

			cell_id(employee, key) {
				return `${employee}::${key}`;
			}

			set_value(employee, key, val, $input) {
				const id = this.cell_id(employee, key);
				const orig = this._values[id];
				const num = flt(val);
				if (!this._values[id] && this._values[id] !== 0) {
					this._values[id] = orig;
				}
				if (flt(orig) !== num) {
					this._dirty.add(id);
					$input.addClass("is-dirty");
				} else {
					this._dirty.delete(id);
					$input.removeClass("is-dirty");
				}
				$input.toggleClass("has-value", num > 0);
				this.update_save_state();
			}

			_approval() {
				return (this._data && this._data.approval) || {};
			}

			_sheet_locked() {
				const a = this._approval();
				if (a.sheet_locked) return true;
				return !!(this._data && this._data.is_finalized);
			}

			update_save_state() {
				const has = this._dirty.size > 0 || this._payment_dirty;
				const finalized = this._data && this._data.is_finalized;
				const locked = this._sheet_locked();
				const approval = this._approval();
				const selected = this.get_selected_payroll_employees().length;

				this.$save_draft
					.prop("disabled", locked || !this._data)
					.toggle(!locked && !!this._data);

				this.$submit_coo
					.toggle(!!approval.can_submit_for_approval)
					.prop("disabled", !approval.can_submit_for_approval || !this._data);

				this.$withdraw_coo
					.toggle(!!approval.can_withdraw_approval)
					.prop("disabled", !approval.can_withdraw_approval);

				this.$approve_coo
					.toggle(!!approval.can_approve)
					.prop("disabled", !approval.can_approve);

				this.$reject_coo
					.toggle(!!approval.can_reject)
					.prop("disabled", !approval.can_reject);

				this.$finalize
					.toggle(!!approval.can_finalize && !finalized)
					.prop("disabled", !approval.can_finalize || finalized || selected === 0);

				this.$dirty_hint.toggleClass("is-visible", has && !locked);
			}

			update_period_status_badge() {
				const ps = (this._data && this._data.period_status) || {};
				const status = ps.status || "Draft";
				const finalized = this._data && this._data.is_finalized;
				let text = status;
				let cls = "label-default";

				if (finalized || status === "Finalized") {
					cls = "label-success";
					text = __("Finalized");
					if (ps.finalized_on) {
						text += ` · ${frappe.datetime.str_to_user(ps.finalized_on)}`;
					}
				} else if (status === "Pending COO Approval") {
					cls = "label-info";
					text = __("Pending COO Approval");
					if (ps.submitted_for_approval_on) {
						text += ` · ${frappe.datetime.str_to_user(ps.submitted_for_approval_on)}`;
					}
				} else if (status === "Approved") {
					cls = "label-success";
					text = __("COO Approved");
					if (ps.approved_on) {
						text += ` · ${frappe.datetime.str_to_user(ps.approved_on)}`;
					}
				} else if (status === "Rejected") {
					cls = "label-danger";
					text = __("Rejected by COO");
					if (ps.rejection_reason) {
						text += ` · ${ps.rejection_reason}`;
					}
				} else if (ps.draft_saved_on) {
					cls = "label-warning";
					text = __("Draft saved") + ` · ${frappe.datetime.str_to_user(ps.draft_saved_on)}`;
				} else {
					text = __("Not saved");
				}

				this.$period_status_badge
					.html(`<span class="label ${cls}">${frappe.utils.escape_html(text)}</span>`)
					.show();
			}

			fmt(v) {
				return this.fmt_plain(v);
			}

			fmt_plain(v) {
				const n = flt(v);
				if (!n) return "—";
				const currency =
					(this._data && this._data.currency) ||
					frappe.defaults.get_global_default("currency") ||
					(frappe.boot.sysdefaults && frappe.boot.sysdefaults.currency);
				if (typeof format_currency === "function") {
					return format_currency(n, currency);
				}
				return frappe.utils.format_number(n, null, { fieldtype: "Float", precision: 2 });
			}

			render_sheet() {
				const d = this._data;
				const earnings = d.earnings || [];
				const deductions = d.deductions || [];
				const salary_cols = d.salary_columns || [];
				const sections = d.sections || [];
				const side = (d.merged_run_rows || []).filter(r => flt(r.payable_amount) > 0);
				this._merged_payments = side;
				const locked = this._sheet_locked();

				if (!earnings.length && !deductions.length) {
					this.$sheet.html(`<div class="vc-empty">${__("No variable components configured.")}</div>`);
					return;
				}

				const salary_col_count = salary_cols.length;
				const earn_cols = earnings.length;
				const ded_cols = deductions.length;
				const payment_cols = (d.payment_columns || []).length || 4;
				const can_manage_roster = this._can_manage_roster();
				const info_cols = can_manage_roster ? 7 : 6;
				const eligible = new Set((d.payroll_eligible || []).map((e) => e));
				const pe_submitted = cint((d.payroll_info || {}).payroll_entry_docstatus) === 1;
				const lock_payroll_checkboxes = pe_submitted && !can_manage_roster;
				const bank_opts = d.bank_options || this._bank_options || [];

				this._vc_log("render sheet payroll state", {
					pe_submitted,
					can_manage_roster,
					lock_payroll_checkboxes,
					is_finalized: !!d.is_finalized,
					payroll_entry: d.payroll_info?.payroll_entry,
					eligible_count: eligible.size,
					selected_count: this._payroll_selected.size,
				});

				let thead = `<thead>
					<tr class="hdr-row-1">
						<th colspan="${info_cols}" class="hdr-info">${__("Employee")}</th>
						<th colspan="${salary_col_count}" class="hdr-salary hdr-group-main">${__("Salary (from Salary Slip)")}</th>
						<th colspan="${earn_cols}" class="hdr-earning hdr-group-main">${__("Variable Earnings")}</th>
						<th colspan="${ded_cols}" class="hdr-deduction hdr-group-main">${__("Variable Deductions")}</th>
						<th colspan="${payment_cols}" class="hdr-payment hdr-group-main">${__("Payment")}</th>
					</tr>
					<tr class="hdr-row-2">
						${can_manage_roster ? `<th class="hdr-info text-center col-remove" title="${__("Check to remove from sheet")}">
							<span class="vc-col-remove-label">${__("Remove")}</span>
							<input type="checkbox" class="vc-remove-select-all" />
						</th>` : ""}
						<th class="hdr-info text-center col-payroll" title="${__("Checked = include in payroll register")}">
							<span class="vc-col-payroll-label">${__("Payroll")}</span>
							<input type="checkbox" class="vc-payroll-select-all" ${lock_payroll_checkboxes ? "disabled" : ""} />
						</th>
						<th class="hdr-info text-center">S.#</th>
						<th class="hdr-info text-center">${__("Sec")}</th>
						<th class="hdr-info col-name">${__("Employee Name")}</th>
						<th class="hdr-info col-desig">${__("Designation")}</th>
						<th class="hdr-info text-center">${__("Dept")}</th>`;

				salary_cols.forEach((c) => {
					thead += `<th class="hdr-salary">${frappe.utils.escape_html(c.label)}</th>`;
				});

				earnings.forEach((c) => {
					thead += `<th class="hdr-earning" title="${frappe.utils.escape_html(c.component)}">${frappe.utils.escape_html(c.label)}</th>`;
				});
				deductions.forEach((c) => {
					thead += `<th class="hdr-deduction" title="${frappe.utils.escape_html(c.component)}">${frappe.utils.escape_html(c.label)}</th>`;
				});
				(d.payment_columns || [
					{ key: "net_pay", label: __("Net Pay") },
					{ key: "payable_amount", label: __("Payable Amount") },
					{ key: "payment_mode", label: __("Mode") },
					{ key: "bank_name", label: __("Bank") },
				]).forEach((c) => {
					thead += `<th class="hdr-payment">${frappe.utils.escape_html(c.label)}</th>`;
				});
				thead += `</tr></thead>`;

				let tbody = "<tbody>";
				const total_cols = info_cols + salary_col_count + earn_cols + ded_cols + payment_cols;

				if (!sections.length && !side.length) {
					tbody += `<tr><td colspan="${total_cols}" class="vc-empty">${__("No active employees for this period.")}</td></tr>`;
				}

				const total_row = (cls, section = "", special = "") => {
					let html = `<tr class="section-total ${cls}" ${special} data-section="${frappe.utils.escape_html(section)}">
						<td colspan="${info_cols}" class="text-right"><strong></strong></td>`;
					const groups = [
						["salary", salary_cols], ["earning", earnings], ["deduction", deductions],
						["payment", [{ key: "net_pay" }, { key: "payable_amount" }]],
					];
					for (const [group, cols] of groups) {
						for (const col of cols) {
							html += `<td class="text-right vc-total-cell" data-total-group="${group}" data-total-key="${col.key}"><strong>—</strong></td>`;
						}
					}
					return html + `<td colspan="2"></td></tr>`;
				};
				this._employee_salary = {};

				sections.forEach((sec) => {
					const col_span = total_cols;
					const only_special = sec.rows?.length
						? sec.rows.every(r => this._is_special_education(r.department))
						: this._is_special_education(sec.label);
					const special = only_special ? "data-special" : "";
					tbody += `<tr class="section-row" ${special}><td colspan="${col_span}">${frappe.utils.escape_html(sec.label)}</td></tr>`;

					if (sec.header_only && !(sec.rows || []).length) {
						return;
					}

					(sec.rows || []).forEach((row) => {
						const sal = row.salary || {};
						this._employee_salary[row.employee] = sal;
						const pay = row.payment || {};
						const saved = locked && row.saved_payable != null ? flt(row.saved_payable) : "";
						const sec_id = frappe.utils.escape_html(sec.label);
						const can_payroll = eligible.has(row.employee);
						const checked = this._payroll_selected.has(row.employee);
						const payroll_title = can_payroll
							? lock_payroll_checkboxes
								? __("Payroll Entry submitted — checkbox locked")
								: __("Include in payroll register")
							: __("Not eligible (missing assignment or already payrolled)");
						const row_class = can_payroll ? "" : " vc-emp-row-ineligible";
						const pay_mode = pay.payment_mode || (row.default_bank_name ? "Bank" : "Cheque");
						const pay_bank = pay.bank_name || row.default_bank_name || "";
						const bank_field = this.build_bank_field(row.employee, pay_bank, pay_mode);
						const slip = sal.salary_slip;
						const slip_link = slip
							? ` <a href="/app/salary-slip/${encodeURIComponent(slip)}" title="${__("Open Salary Slip")}" class="vc-slip-link">↗</a>`
							: "";
						tbody += `<tr class="vc-emp-row${row_class}" data-employee="${frappe.utils.escape_html(row.employee)}"
							${this._is_special_education(row.department) ? "data-special" : ""}
							data-section="${sec_id}" data-saved-payable="${saved}"
							data-payroll-eligible="${can_payroll ? 1 : 0}"
							data-default-bank="${frappe.utils.escape_html(row.default_bank_name || "")}"
							data-department="${frappe.utils.escape_html(row.department || __("No Department"))}"
							data-employment-type="${frappe.utils.escape_html(row.employment_type || "")}"
							data-slip-net="${flt(sal.net_pay)}"
							data-assignment-gross="${flt(sal.assignment_gross || sal.gross_pay)}"
							data-base-gross="${flt(sal.gross_pay)}"
							data-slip-deduction="${flt(sal.total_deduction)}"
							data-gross-prorated="${sal.gross_prorated ? 1 : 0}"
							data-pf-applicable="${row.pf_applicable ? 1 : 0}"
							data-pf-rate="${flt(row.pf_rate)}"
							data-pf-formula-base="${frappe.utils.escape_html(row.pf_formula_base || "Gross")}"
							data-income-tax="${flt(row.income_tax)}">
							${can_manage_roster ? `<td class="text-center col-remove col-sticky-remove">
								<input type="checkbox" class="vc-remove-cb" data-employee="${frappe.utils.escape_html(row.employee)}"
									title="${__("Check to remove this employee from sheet")}" />
							</td>` : ""}
							<td class="text-center col-payroll col-sticky-payroll">
								<input type="checkbox" class="vc-payroll-cb" data-employee="${frappe.utils.escape_html(row.employee)}"
									${checked ? "checked" : ""} ${!can_payroll || lock_payroll_checkboxes ? "disabled" : ""}
									title="${frappe.utils.escape_html(payroll_title)}" />
							</td>
							<td class="text-center col-sticky">${row.serial || ""}</td>
							<td class="text-center">${row.section_no || ""}</td>
							<td class="col-name col-sticky-2"><strong>${frappe.utils.escape_html(row.employee_name)}</strong><br><span class="text-muted" style="font-size:9px">${frappe.utils.escape_html(row.employee)}</span></td>
							<td class="col-desig">${frappe.utils.escape_html(row.designation)}</td>
							<td class="text-center">${frappe.utils.escape_html((row.department || "").substring(0, 12))}</td>`;

						salary_cols.forEach((col) => {
							const key = col.key;
							if (key === "payment_days") {
								const att = row.attendance || {};
								const days = flt(sal.payment_days);
								const total = flt(sal.total_working_days);
								let display = total ? `${days}/${total}` : days ? String(days) : "—";
								let days_title = "";
								if (att.has_attendance && flt(att.month_days)) {
									display = `${flt(att.payable_days)}/${flt(att.month_days)}`;
									days_title = __(
										"Payable {0} / month {1} (present: {2}, paid leave: {3}, absents+late: {4})",
										[
											flt(att.payable_days),
											flt(att.month_days),
											flt(att.present_days),
											flt(att.leave_days),
											flt(att.deduction_days),
										]
									);
									if (flt(att.unsynced_leave_days)) {
										days_title += __(
											" — includes {0} leave day(s) approved after the attendance sheet was last saved",
											[flt(att.unsynced_leave_days)]
										);
									}
								}
								const ea = att.employee_attendance;
								const ea_link = ea
									? ` <a href="/app/employee-attendance/${encodeURIComponent(ea)}" title="${__("Employee Attendance")}" class="vc-slip-link">↗</a>`
									: sal.has_attendance === 0 && !sal.has_slip
										? ` <span class="text-danger" title="${__("No Employee Attendance for this month")}">!</span>`
										: "";
								tbody += `<td class="text-right vc-salary-cell" data-salary-col="${key}"${days_title ? ` title="${frappe.utils.escape_html(days_title)}"` : ""}>${display}${ea_link}</td>`;
								return;
							}
							if (key === "arrear_2") {
								const val = flt((row.amounts || {}).arrear_2);
								const id = this.cell_id(row.employee, key);
								this._values[id] = val;
								const ads = (row.additional_salary || {}).arrear_2 || "";
								const val_class = val > 0 ? "has-value" : "";
								const component = col.component || "Arrear 2";
								tbody += `<td class="text-right vc-salary-cell" data-salary-col="arrear_2">
									<input type="number" min="0" step="0.01" class="vc-input vc-arrear-2-input ${val_class}"
										data-type="earning" data-employee="${frappe.utils.escape_html(row.employee)}"
										data-key="arrear_2" data-component="${frappe.utils.escape_html(component)}"
										data-ads="${ads ? frappe.utils.escape_html(ads) : ""}" value="${val || ""}"
										${locked ? "readonly" : ""} />
								</td>`;
								return;
							}
							if (key === "gross_pay") {
								const base_gross =
									flt(sal.assignment_gross) || flt(sal.perm_gross) || flt(sal.gross_pay);
								const init_gross = base_gross + flt((row.amounts || {}).arrear_2);
								tbody += `<td class="text-right vc-salary-cell" data-salary-col="gross_pay"><span class="vc-gross-preview">${init_gross ? this.fmt(init_gross) : "—"}</span></td>`;
								return;
							}
							if (key === "total_deduction") {
								tbody += `<td class="text-right vc-salary-cell" data-salary-col="total_deduction"><span class="vc-ded-preview">${flt(sal.total_deduction) ? this.fmt(sal.total_deduction) : "—"}</span></td>`;
								return;
							}
							const v = flt(sal[key]);
							tbody += `<td class="text-right vc-salary-cell" data-salary-col="${key}">${v ? this.fmt(v) : "—"}</td>`;
						});

						earnings.forEach((col) => {
							const key = col.key;
							const val = flt((row.amounts || {})[key]);
							const id = this.cell_id(row.employee, key);
							this._values[id] = val;
							const ads = (row.additional_salary || {})[key] || "";
							const val_class = val > 0 ? "has-value" : "";
							tbody += `<td class="text-right">
								<input type="number" min="0" step="0.01" class="vc-input ${val_class}"
									data-type="earning" data-employee="${frappe.utils.escape_html(row.employee)}"
									data-key="${key}" data-component="${frappe.utils.escape_html(col.component)}"
									data-ads="${ads ? frappe.utils.escape_html(ads) : ""}" value="${val || ""}" />
							</td>`;
						});

						deductions.forEach((col) => {
							const key = col.key;
							const val = flt((row.amounts || {})[key]);
							const id = this.cell_id(row.employee, key);
							this._values[id] = val;
							const ads = (row.additional_salary || {})[key] || "";
							const readonly = col.readonly ? "readonly" : "";
							const ro_class = col.readonly ? "is-readonly is-computed" : "";
							const val_class = val > 0 ? "has-value" : "";
							let field_title = "";
							if (key === "pf") {
								field_title = __("Auto: PF rate × {0} (from assignment + earnings)", [
									row.pf_formula_base || "Gross",
								]);
							} else if (key === "tax") {
								field_title = __("Default from Employee Income Tax ({0}); edit if incorrect", [
									row.income_tax ? this.fmt_plain(row.income_tax) : "0",
								]);
							}
							tbody += `<td class="text-right">
								<input type="number" min="0" step="0.01" class="vc-input ${ro_class} ${val_class}"
									data-type="deduction" data-employee="${frappe.utils.escape_html(row.employee)}"
									data-key="${key}" data-component="${frappe.utils.escape_html(col.component)}"
									data-ads="${ads ? frappe.utils.escape_html(ads) : ""}" value="${val || ""}" ${readonly}
									${field_title ? `title="${frappe.utils.escape_html(field_title)}"` : ""} />
							</td>`;
						});

						tbody += `<td class="text-right vc-payment-cell vc-net-final">${slip_link ? `<span class="vc-net-final-amt">—</span>${slip_link}` : `<span class="vc-net-final-amt">—</span>`}</td>
							<td class="text-right vc-payment-cell vc-payable-cell">
								<input type="number" min="0" step="0.01" class="vc-payable-input vc-payable-auto"
									data-employee="${frappe.utils.escape_html(row.employee)}"
									value=""
									readonly tabindex="-1"
									title="${saved !== "" ? __("Saved payable for this period") : __("Auto-calculated from net pay")}"
									${locked ? "readonly" : ""} />
							</td>
							<td class="text-center vc-payment-cell">
								<select class="vc-payment-mode form-control input-xs" data-employee="${frappe.utils.escape_html(row.employee)}"
									${locked ? "disabled" : ""}>
									<option value="Cheque" ${pay_mode === "Cheque" ? "selected" : ""}>${__("Cheque")}</option>
									<option value="Bank" ${pay_mode === "Bank" ? "selected" : ""}>${__("Bank")}</option>
								</select>
							</td>
							<td class="vc-payment-cell vc-bank-cell">${bank_field}</td>`;
						tbody += `</tr>`;
					});

					if ((sec.rows || []).length) tbody += total_row("vc-sec-total", sec.label, special);
				});

				if (side.length) {
					const special = side.every(r => this._is_special_education(r.department)) ? "data-special" : "";
					tbody += this._render_side_rows(side, info_cols, total_cols, special);
					tbody += total_row("vc-side-total", "", special);
				}
				if (side.length || sections.some((s) => (s.rows || []).length)) {
					tbody += total_row("vc-grand-total");
				}

				tbody += "</tbody>";

				const bank_datalist = this.build_bank_datalist(bank_opts);
				const sheet_locked = this._sheet_locked() ? " vc-sheet-locked vc-sheet-fully-locked" : "";

				this.$sheet.html(`
					<div class="vc-head">
						<div class="org-name">${frappe.utils.escape_html(d.title || "")}</div>
						<div class="sheet-title">${frappe.utils.escape_html(d.subtitle || "")}</div>
						<div class="sheet-sub">${frappe.utils.escape_html(d.company || "")} · ${frappe.utils.escape_html(d.period_label || "")} · <strong class="vc-paid-count"></strong> · ${locked ? __("Saved payables where available. Net Pay shows the current calculation.") : __("Live preview")}</div>
					</div>
					${bank_datalist}
					<table class="vc-table${sheet_locked}">${thead}${tbody}</table>
				`);

				const self = this;
				this.$sheet.find("input.vc-input:not([readonly])").on("input change", function () {
					const $el = $(this);
					self.set_value($el.data("employee"), $el.data("key"), $el.val(), $el);
					self.recalc_totals();
				});

				this.$sheet.find(".vc-remove-cb").on("change", function () {
					const emp = $(this).data("employee");
					if (this.checked) {
						self._remove_selected.add(emp);
					} else {
						self._remove_selected.delete(emp);
					}
					self._vc_log("remove checkbox changed", {
						employee: emp,
						checked: this.checked,
						remove_selected_count: self._remove_selected.size,
					});
					self.sync_remove_select_all();
				});

				this.$sheet.find(".vc-remove-select-all").on("change", function () {
					const checked = this.checked;
					self._vc_log("remove select-all changed", { checked });
					self.$sheet.find(".vc-remove-cb").each(function () {
						$(this).prop("checked", checked);
						const emp = $(this).data("employee");
						if (checked) {
							self._remove_selected.add(emp);
						} else {
							self._remove_selected.delete(emp);
						}
					});
				});

				this.$sheet.find(".vc-side-select-all, .vc-side-cb").on("change", function () {
					if ($(this).hasClass("vc-side-select-all")) {
						self.$sheet.find(".vc-side-cb").prop("checked", this.checked);
					}
					self.sync_payroll_select_all();
					self.recalc_totals();
				});

				this.$sheet.find(".vc-payroll-cb").on("change", function () {
					if (this.disabled) {
						self._vc_log("payroll checkbox blocked (disabled)", {
							employee: $(this).data("employee"),
							checked: this.checked,
						});
						return;
					}
					const emp = $(this).data("employee");
					if (this.checked) {
						self._payroll_selected.add(emp);
					} else {
						self._payroll_selected.delete(emp);
					}
					self._vc_log("payroll checkbox changed", {
						employee: emp,
						checked: this.checked,
						selected_count: self._payroll_selected.size,
					});
					self.update_payroll_panel();
					self.sync_payroll_select_all();
					self.recalc_totals();
				});

				this.$sheet.find(".vc-payroll-select-all").on("change", function () {
					if (this.disabled) {
						self._vc_log("select-all blocked (disabled)");
						return;
					}
					self._vc_log("select-all changed", { checked: this.checked });
					self.set_all_payroll_checkboxes(this.checked);
				});

				const $all_cb = this.$sheet.find(".vc-payroll-cb");
				const $enabled_cb = $all_cb.filter(":not(:disabled)");
				const $checked_cb = $enabled_cb.filter(":checked");
				const $remove_cb = this.$sheet.find(".vc-remove-cb");
				this._vc_log("checkbox summary after render", {
					payroll_total: $all_cb.length,
					payroll_enabled: $enabled_cb.length,
					payroll_disabled: $all_cb.length - $enabled_cb.length,
					payroll_checked: $checked_cb.length,
					remove_column: $remove_cb.length,
				});

				this.$sheet.find(".vc-payment-mode").on("change", function () {
					const $tr = $(this).closest("tr.vc-emp-row");
					const mode = $(this).val();
					const emp = $tr.data("employee");
					const pay_bank = ($tr.data("default-bank") || "").toString();
					const $cell = $tr.find(".vc-bank-cell");
					$cell.html(self.build_bank_field(emp, pay_bank, mode));
					self._payment_dirty = true;
					self.recalc_totals();
					self.update_save_state();
				});

				this.$sheet.off(".vcBank").on("change.vcBank input.vcBank", ".vc-payment-bank:not(.is-bank-off)", function () {
					self.recalc_totals();
					self._payment_dirty = true;
					self.update_save_state();
				});

				// Keep the original nodes so switching the filter preserves edits and checkboxes.
				this._sheet_rows = this.$sheet.find("tbody > tr");
				this._apply_special_filter();
			}

			_apply_special_filter() {
				if (!this._sheet_rows) return;
				const $rows = this._sheet_rows.detach();
				const $visible = this._include_special ? $rows : $rows.filter((_, row) => !row.hasAttribute("data-special"));
				this.$sheet.find("table.vc-table > tbody").append($visible);
				$visible.filter(".vc-emp-row, .vc-side-row").each((i, row) => {
					$(row).find(".col-sticky").text(i + 1);
				});
				this.sync_remove_select_all();
				this.sync_payroll_select_all();
				this.recalc_totals();
			}

			build_bank_datalist(bank_opts) {
				const opts = [...new Set(bank_opts || [])];
				let html = `<datalist id="vc-bank-datalist">`;
				opts.forEach((b) => {
					html += `<option value="${frappe.utils.escape_html(b)}">`;
				});
				html += `</datalist>`;
				return html;
			}

			build_bank_field(employee, selected_bank, payment_mode) {
				const locked = this._sheet_locked();
				const is_bank = payment_mode === "Bank";
				const val = frappe.utils.escape_html(selected_bank || "");
				if (!is_bank) {
					return `<input type="text" class="vc-payment-bank form-control input-xs is-bank-off"
						readonly tabindex="-1" placeholder="${__("Set Mode to Bank")}" value="" />`;
				}
				return `<input type="text" class="vc-payment-bank form-control input-xs"
					list="vc-bank-datalist" data-employee="${frappe.utils.escape_html(employee)}"
					value="${val}" placeholder="${__("Type or pick bank")}"
					${locked ? "readonly" : ""} autocomplete="off" />`;
			}

			_row_arrear_2($tr) {
				const $in = $tr.find('input[data-key="arrear_2"]');
				return $in.length ? flt($in.val()) : 0;
			}

			_row_projected_totals($tr) {
				const baseGross = this._row_base_gross($tr);
				const arrear2 = this._row_arrear_2($tr);
				const { earn } = this._row_variable_sums($tr);
				const grossPay = baseGross + arrear2;
				const projectedGross = grossPay + earn;

				const pfApplicable = flt($tr.attr("data-pf-applicable")) > 0;
				const pfRate = flt($tr.attr("data-pf-rate"));
				const pfUseGross = ($tr.attr("data-pf-formula-base") || "Gross") === "Gross";
				const pfBase = pfUseGross ? grossPay : baseGross;
				const pfAmt = pfApplicable && pfRate ? (pfBase * pfRate) / 100 : 0;
				const $pf = $tr.find('input[data-key="pf"]');
				if ($pf.length) {
					$pf.val(pfAmt ? pfAmt : "");
					$pf.toggleClass("has-value", pfAmt > 0);
				}

				const $tax = $tr.find('input[data-key="tax"]');
				if ($tax.length && !$tax.prop("readonly") && $tax.val() === "") {
					const empTax = flt($tr.data("income-tax"));
					if (empTax > 0) $tax.val(empTax);
				}
				if ($tax.length) {
					$tax.toggleClass("has-value", flt($tax.val()) > 0);
				}

				const projectedDed = this._row_total_deduction($tr);
				const projectedNet = Math.max(0, projectedGross - projectedDed);
				return { baseGross, arrear2, earn, grossPay, projectedGross, projectedDed, projectedNet };
			}

			row_payable_amount($tr, projectedNet, for_payroll_summary) {
				const saved = $tr.attr("data-saved-payable");
				const amount = saved ? flt(saved) : Math.max(0, projectedNet);
				if (for_payroll_summary) {
					const included = $tr.find(".vc-payroll-cb").is(":checked");
					return included ? amount : 0;
				}
				return amount;
			}

			update_payable_input($tr, projectedNet) {
				const $payIn = $tr.find(".vc-payable-input");
				if (!$payIn.length) return;
				const amt = this.row_payable_amount($tr, projectedNet, false);
				$payIn.val(amt > 0 ? amt : "");
				$payIn.toggleClass("has-value", amt > 0);
			}

			collect_all_payment_entries() {
				const entries = [];
				const self = this;
				this.$sheet.find("tbody tr.vc-emp-row").each(function () {
					const row = self.collect_payment_row($(this));
					if (row) entries.push(row);
				});
				return entries;
			}

			collect_payment_row($tr) {
				const employee = $tr.data("employee");
				if (!employee) return null;
				const mode = $tr.find(".vc-payment-mode").val() || "Cheque";
				let bank = $tr.find(".vc-payment-bank").val() || "";
				if (mode !== "Bank") bank = "";
				const { projectedNet } = this._row_projected_totals($tr);
				return {
					employee,
					payment_mode: mode,
					bank_name: bank,
					payable_amount: projectedNet > 0 ? projectedNet : null,
				};
			}

			collect_all_variable_entries_for_save() {
				const manual = this.collect_all_variable_entries();
				const pf = this.collect_pf_entries();
				const seen = new Set();
				const out = [];
				[...manual, ...pf].forEach((e) => {
					const id = `${e.employee}::${e.component_key}`;
					if (seen.has(id)) return;
					seen.add(id);
					out.push(e);
				});
				return out;
			}

			save_draft() {
				if (this._sheet_locked()) {
					frappe.show_alert({
						message: __("Period is locked (pending/approved/finalized)"),
						indicator: "orange",
					});
					return;
				}
				const period = this.get_period_args();
				const payment_entries = this.collect_all_payment_entries();
				const variable_entries = this.collect_all_variable_entries_for_save();

				frappe.call({
					method: "tif_customization.tif_customization.page.variable_components.variable_components.save_period_draft",
					args: {
						...period,
						save_additional_salary: 1,
						payment_entries: JSON.stringify(payment_entries),
						variable_entries: JSON.stringify(variable_entries),
					},
					freeze: true,
					freeze_message: __("Saving draft…"),
					timeout: 300,
					callback: (r) => {
						const m = r.message || {};
						frappe.show_alert({ message: m.message || __("Draft saved"), indicator: "green" }, 8);
						this._dirty.clear();
						this._payment_dirty = false;
						this.load_sheet();
					},
					error: (r) => {
						frappe.msgprint({
							title: __("Save failed"),
							message: (r && r.message) || __("Could not save draft"),
							indicator: "red",
						});
					},
				});
			}

			submit_for_coo_approval() {
				if (!this._approval().can_submit_for_approval) {
					frappe.show_alert({ message: __("Cannot submit for approval"), indicator: "orange" });
					return;
				}
				const period = this.get_period_args();
				const payment_entries = this.collect_all_payment_entries();
				const variable_entries = this.collect_all_variable_entries_for_save();

				frappe.confirm(
					__("Save this sheet and submit to COO (Shahid Khan) for approval?"),
					() => {
						frappe.call({
							method: "tif_customization.tif_customization.page.variable_components.variable_components.submit_for_coo_approval",
							args: {
								...period,
								payment_entries: JSON.stringify(payment_entries),
								variable_entries: JSON.stringify(variable_entries),
							},
							freeze: true,
							freeze_message: __("Submitting to COO…"),
							timeout: 300,
							callback: (r) => {
								const m = r.message || {};
								frappe.show_alert(
									{ message: m.message || __("Submitted for COO approval"), indicator: "blue" },
									10,
								);
								this._dirty.clear();
								this._payment_dirty = false;
								this.load_sheet();
							},
							error: (r) => {
								frappe.msgprint({
									title: __("Submit failed"),
									message: (r && r.message) || __("Could not submit"),
									indicator: "red",
								});
							},
						});
					},
				);
			}

			withdraw_coo_submission() {
				if (!this._approval().can_withdraw_approval) {
					frappe.show_alert({ message: __("Cannot withdraw"), indicator: "orange" });
					return;
				}
				frappe.confirm(__("Withdraw COO submission and return this period to Draft?"), () => {
					frappe.call({
						method: "tif_customization.tif_customization.page.variable_components.variable_components.withdraw_coo_submission",
						args: this.get_period_args(),
						freeze: true,
						callback: (r) => {
							frappe.show_alert({
								message: (r.message && r.message.message) || __("Withdrawn"),
								indicator: "orange",
							});
							this.load_sheet();
						},
					});
				});
			}

			approve_coo_period() {
				if (!this._approval().can_approve) {
					frappe.show_alert({ message: __("Only COO can approve"), indicator: "orange" });
					return;
				}
				const d = new frappe.ui.Dialog({
					title: __("Approve Variable Components"),
					fields: [
						{
							fieldname: "remarks",
							fieldtype: "Small Text",
							label: __("Remarks (optional)"),
						},
					],
					primary_action_label: __("Approve"),
					primary_action: (values) => {
						d.hide();
						frappe.call({
							method: "tif_customization.tif_customization.page.variable_components.variable_components.approve_variable_period",
							args: {
								...this.get_period_args(),
								remarks: values.remarks || "",
							},
							freeze: true,
							freeze_message: __("Approving…"),
							callback: (r) => {
								frappe.show_alert({
									message: (r.message && r.message.message) || __("Approved"),
									indicator: "green",
								});
								this.load_sheet();
							},
						});
					},
				});
				d.show();
			}

			reject_coo_period() {
				if (!this._approval().can_reject) {
					frappe.show_alert({ message: __("Only COO can reject"), indicator: "orange" });
					return;
				}
				const d = new frappe.ui.Dialog({
					title: __("Reject Variable Components"),
					fields: [
						{
							fieldname: "reason",
							fieldtype: "Small Text",
							label: __("Rejection reason"),
							reqd: 1,
						},
					],
					primary_action_label: __("Reject"),
					primary_action: (values) => {
						d.hide();
						frappe.call({
							method: "tif_customization.tif_customization.page.variable_components.variable_components.reject_variable_period",
							args: {
								...this.get_period_args(),
								reason: values.reason,
							},
							freeze: true,
							freeze_message: __("Rejecting…"),
							callback: (r) => {
								frappe.show_alert({
									message: (r.message && r.message.message) || __("Rejected"),
									indicator: "orange",
								});
								this.load_sheet();
							},
						});
					},
				});
				d.show();
			}

			finalize_period() {
				if (this._data && this._data.is_finalized) {
					frappe.show_alert({ message: __("Already finalized"), indicator: "orange" });
					return;
				}
				if (!this._approval().can_finalize) {
					frappe.show_alert({
						message: __("COO must approve this period before Finalize"),
						indicator: "orange",
					});
					return;
				}
				const employees = this.get_selected_payroll_employees();
				if (!employees.length) {
					frappe.show_alert({ message: __("Select employees for payroll"), indicator: "orange" });
					return;
				}
				const period = this.get_period_args();
				const payment_entries = this.collect_all_payment_entries();
				const variable_entries = this.collect_all_variable_entries_for_save();

				frappe.confirm(
					__(
						"Finalize this COO-approved period and create Payroll Entry + Salary Slips for {0} employee(s)? This cannot be undone from this page.",
						[employees.length],
					),
					() => {
						frappe.call({
							method: "tif_customization.tif_customization.page.variable_components.variable_components.finalize_variable_period",
							args: {
								...period,
								employees: JSON.stringify(employees),
								payment_entries: JSON.stringify(payment_entries),
								variable_entries: JSON.stringify(variable_entries),
							},
							freeze: true,
							freeze_message: __("Finalizing payroll…"),
							timeout: 600,
							callback: (r) => {
								const m = r.message || {};
								let html = frappe.utils.escape_html(m.message || __("Finalized"));
								if (m.payroll_entry) {
									html += `<br><a href="/app/payroll-entry/${encodeURIComponent(m.payroll_entry)}">${__("Open Payroll Entry")}</a>`;
								}
								frappe.msgprint({ title: __("Payroll finalized"), message: html, indicator: "green" });
								this._dirty.clear();
								this._payment_dirty = false;
								this.load_sheet();
							},
							error: (r) => {
								frappe.msgprint({
									title: __("Finalize failed"),
									message: (r && r.message) || __("Could not finalize"),
									indicator: "red",
								});
							},
						});
					},
				);
			}

			render_payment_summary(summary) {
				if (!this.$payment_summary || !this.$payment_summary.length) return;
				const s = summary || {};
				if (!s.total_headcount && !s.total_amount) {
					this.$payment_summary.html(
						`<div class="vc-payment-summary__empty text-muted">${__("Select employees and enter amounts to see payment summary.")}</div>`,
					);
					return;
				}

				const payment_total = `<tfoot><tr>
					<th scope="row">${__("Total")}</th>
					<th class="text-right">${s.total_headcount}</th>
					<th class="text-right">${this.fmt_plain(s.total_amount)}</th>
				</tr></tfoot>`;

				let by_bank_rows = "";
				(s.by_bank || []).forEach((row) => {
					by_bank_rows += `<tr>
						<td>${frappe.utils.escape_html(row.label)}</td>
						<td class="text-right">${row.headcount}</td>
						<td class="text-right">${this.fmt_plain(row.amount)}</td>
					</tr>`;
				});

				let by_mode_rows = "";
				(s.by_mode || []).forEach((row) => {
					by_mode_rows += `<tr>
						<td>${frappe.utils.escape_html(row.label)}</td>
						<td class="text-right">${row.headcount}</td>
						<td class="text-right">${this.fmt_plain(row.amount)}</td>
					</tr>`;
				});

				const groups = [__("Main staff {0}", [s.sheet_headcount])];
				if (s.side_headcount) groups.push(`${frappe.utils.escape_html(s.side_run)} ${s.side_headcount}`);
				if (s.sp_headcount) groups.push(__("Special Education {0}", [s.sp_headcount]));
				this.$payment_summary.html(`
					<h4>${__("Salary Payment Summary")} <span class="text-muted">(${__("selected employees")})</span></h4>
					${groups.length > 1 ? `<div class="text-muted vc-summary-recon">${groups.join(" + ")} = ${__("{0} employees", [s.total_headcount])}</div>` : ""}
					${this._special_note(s)}
					<div class="vc-payment-summary__cards">
						<div class="vc-summary-card">
							<div class="vc-summary-card__label">${__("Total headcount")}</div>
							<div class="vc-summary-card__value">${s.total_headcount || 0}</div>
						</div>
						<div class="vc-summary-card vc-summary-card--amount">
							<div class="vc-summary-card__label">${__("Total payable amount")}</div>
							<div class="vc-summary-card__value">${this.fmt_plain(s.total_amount)}</div>
						</div>
						<div class="vc-summary-card" title="${__("Income tax in the component calculations")}">
							<div class="vc-summary-card__label">${__("Calculated tax")}</div>
							<div class="vc-summary-card__value">${this.fmt_plain(s.total_tax || 0)}</div>
						</div>
						<div class="vc-summary-card vc-summary-card--amount" title="${__("Net pay + tax. Compare this with the Excel salary sheet total.")}">
							<div class="vc-summary-card__label">${__("Net + Tax (as Excel)")}</div>
							<div class="vc-summary-card__value">${this.fmt_plain(flt(s.calculated_net) + flt(s.total_tax))}</div>
						</div>
					</div>
					<div class="vc-payment-summary__tables">
						<div class="vc-summary-table-wrap">
							<h5>${__("By payment mode")}</h5>
							<table class="table table-bordered table-sm vc-summary-table">
								<thead><tr><th>${__("Mode")}</th><th class="text-right">${__("Headcount")}</th><th class="text-right">${__("Amount")}</th></tr></thead>
								<tbody>${by_mode_rows || `<tr><td colspan="3" class="text-muted">${__("No data")}</td></tr>`}</tbody>
								${payment_total}
							</table>
						</div>
						<div class="vc-summary-table-wrap">
							<h5>${__("By bank")}</h5>
							<table class="table table-bordered table-sm vc-summary-table">
								<thead><tr><th>${__("Bank / Cheque")}</th><th class="text-right">${__("Headcount")}</th><th class="text-right">${__("Amount")}</th></tr></thead>
								<tbody>${by_bank_rows || `<tr><td colspan="3" class="text-muted">${__("No data")}</td></tr>`}</tbody>
								${payment_total}
							</table>
						</div>
					</div>
				`);
			}

			// Report-only checkboxes must stay outside the main payroll selection and save selectors.
			_render_side_rows(rows, info_cols, total_cols, special) {
				const esc = frappe.utils.escape_html;
				const d = this._data;
				const label = esc(rows[0].run || __("Field Officers"));
				let html = `<tr class="section-row" ${special}><td colspan="${total_cols}"><label class="mb-0">
					<input type="checkbox" class="vc-side-select-all" checked> ${label}
				</label> · <span class="vc-side-count"></span> · ${__("Selection affects this report only. Edit payments in their own period.")}</td></tr>`;
				const money = v => `<td class="text-right">${this.fmt_plain(v)}</td>`;
				rows.forEach((r, i) => {
					const salary = this._side_salary(r);
					html += `<tr class="vc-side-row vc-row-included" data-payment-index="${i}" ${this._is_special_education(r.department) ? "data-special" : ""}>
						${info_cols === 7 ? '<td class="col-sticky-remove"></td>' : ""}
						<td class="text-center col-payroll col-sticky-payroll">
							<input type="checkbox" class="vc-side-cb" checked
								aria-label="${esc(__("Include {0} in this report", [r.employee_name || r.employee]))}" />
						</td>
						<td class="text-center col-sticky">${cint(d.employee_count) + i + 1}</td><td></td>
						<td class="col-name col-sticky-2"><strong>${esc(r.employee_name || r.employee)}</strong><br>${esc(r.employee)}</td>
						<td class="col-desig">${esc(r.designation || "")}</td><td title="${esc(r.department || "")}">${esc((r.department || "").slice(0, 12))}</td>`;
					for (const col of d.salary_columns) {
						html += col.key === "payment_days" ? `<td class="text-right">${flt(r.days)}</td>` : money(salary[col.key]);
					}
					for (const col of [...d.earnings, ...d.deductions]) html += money(r.amounts?.[col.key]);
					html += `${money(r.projected_net_pay)}${money(r.payable_amount)}
						<td>${esc(r.payment_mode || "Cheque")}</td><td>${esc(r.payment_mode === "Bank" ? r.bank_name || "" : "")}</td></tr>`;
				});
				return html;
			}

			_side_salary(r) {
				return { gross_pay: r.projected_gross_pay, total_deduction: r.projected_total_deduction,
					arrear_2: r.amounts?.arrear_2, perm_gross: r.perm_gross, contract_gross: r.contract_gross };
			}

			render_payroll_register_summary(summary) {
				if (!this.$payroll_register_summary || !this.$payroll_register_summary.length) return;
				const s = summary || {};
				const departments = s.by_department || [];
				let department_rows = "";

				departments.forEach((row) => {
					department_rows += `<tr>
						<td>${frappe.utils.escape_html(row.label)}</td>
						<td class="text-right">${row.headcount}</td>
						<td class="text-right">${this.fmt_plain(row.amount)}</td>
					</tr>`;
				});

				const month_kpis = this._get_month_kpis_for_display(s);
				// Show the components of the selected total.
				let breakdown_html = "";
				if (s.side_headcount || s.sp_headcount) {
					breakdown_html += `<span>${__("Main staff")} <strong>${s.sheet_headcount}</strong> · <strong>${this.fmt_plain(s.sheet_amount)}</strong></span>`;
				}
				if (s.side_headcount) {
					breakdown_html += `<span title="${__("Saved payments of the {0} run for this month", [s.side_run])}">${frappe.utils.escape_html(s.side_run)} <strong>${s.side_headcount}</strong> · <strong>${this.fmt_plain(s.side_amount)}</strong></span>`;
				}
				if (s.sp_headcount) {
					breakdown_html += `<span>${__("Special Education")} <strong>${s.sp_headcount}</strong> · <strong>${this.fmt_plain(s.sp_amount)}</strong></span>`;
				}
				let month_kpi_html = "";
				if (month_kpis.length) {
					month_kpi_html = `<div class="vc-payroll-register-month-kpis">
						${month_kpis
							.map((m) => {
								const current_cls = m.is_current ? " is-current" : "";
								return `<div class="vc-month-kpi${current_cls}" title="${frappe.utils.escape_html(
									m.period_label || m.label,
								)}">
									<div class="vc-month-kpi__label">${frappe.utils.escape_html(m.label)}</div>
									<div class="vc-month-kpi__range text-muted">${frappe.utils.escape_html(
										m.range || "",
									)}</div>
									<div class="vc-month-kpi__stats">
										<div class="vc-month-kpi__stat">
											<span class="vc-month-kpi__stat-label">${__("Headcount")}</span>
											<span class="vc-month-kpi__stat-value">${m.headcount || 0}</span>
										</div>
										<div class="vc-month-kpi__stat">
											<span class="vc-month-kpi__stat-label">${__("Amount")}</span>
											<span class="vc-month-kpi__stat-value">${this.fmt_plain(m.amount || 0)}</span>
										</div>
									</div>
								</div>`;
							})
							.join("")}
					</div>`;
				}

				const dept_kpi_html = this._render_department_kpi_cards(departments);

				this.$payroll_register_summary.html(`
					${Math.abs(s.difference) >= 0.005 ? `<div class="alert alert-warning">${__(
						"Saved payables differ from calculated net pay by {0}. Review the Net Pay and Payable Amount columns before approval or finalization.",
						[this.fmt_plain(Math.abs(s.difference))]
					)}</div>` : ""}
					<div class="vc-payroll-register-summary__head">
						<div>
							<h4>${__("Payroll Register")}</h4>
							<div class="text-muted">${__("Department wise headcount and payable amount for selected payroll employees")}</div>
						</div>
						<div class="vc-payroll-register-summary__totals">
							<span><strong>${s.total_headcount || 0}</strong> ${__("Headcount")}</span>
							<span><strong>${this.fmt_plain(s.total_amount || 0)}</strong> ${__("Amount")}</span>
							${breakdown_html}
						</div>
					</div>
					${this._special_note(s)}
					${month_kpi_html}
					${dept_kpi_html}
					${this._render_department_type_chart(departments)}
				`);
			}

			_special_note(s) {
				if (!s.sp_calculated) return "";
				return `<div class="text-muted">${__("Includes {0} in calculated Special Education pay without saved payment entries.", [this.fmt_plain(s.sp_calculated)])}</div>`;
			}

			_is_special_education(label) {
				return /special\s*(education|child)|sp\.ed/i.test(label || "");
			}

			// Each visible payment belongs to one group and contributes once to every breakdown.
			_add_to_register_summary(summary, { department, employment_type, mode, bank, amount, tax, side_run }) {
				if (this._is_special_education(department)) {
					summary.sp_headcount += 1;
					summary.sp_amount += amount;
				} else if (side_run) {
					summary.side_headcount += 1;
					summary.side_amount += amount;
					summary.side_run = side_run;
				} else {
					summary.sheet_headcount += 1;
					summary.sheet_amount += amount;
				}
				summary.total_headcount += 1;
				summary.total_amount += amount;
				summary.total_tax += tax || 0;
				if (!summary.by_department[department]) {
					summary.by_department[department] = { label: department, headcount: 0, amount: 0, by_type: {} };
				}
				const dep = summary.by_department[department];
				dep.headcount += 1;
				dep.amount += amount;
				const emp_type = String(employment_type || "").replace(/\s+/g, " ").trim() || __("Not set");
				if (!dep.by_type[emp_type]) dep.by_type[emp_type] = { headcount: 0, amount: 0 };
				dep.by_type[emp_type].headcount += 1;
				dep.by_type[emp_type].amount += amount;
				if (!summary.by_mode[mode]) summary.by_mode[mode] = { label: mode, headcount: 0, amount: 0 };
				summary.by_mode[mode].headcount += 1;
				summary.by_mode[mode].amount += amount;
				if (!summary.by_bank[bank]) summary.by_bank[bank] = { label: bank, headcount: 0, amount: 0 };
				summary.by_bank[bank].headcount += 1;
				summary.by_bank[bank].amount += amount;
			}

			_render_department_type_chart(departments) {
				const rows = (departments || []).filter((d) => d.headcount > 0);
				if (!rows.length) {
					return `<div class="vc-dept-chart text-muted">${__("No payroll employees selected")}</div>`;
				}
				const known = {
					"Full Time - (Permanent)": "#5b5bd6",
					"Part Time - (Permanent)": "#e8692c",
					"Contract Base - As per need": "#1a9e77",
					"Contract Base - (Fixed Salary)": "#e0365a",
					"Full Time (Probation)": "#8b45e6",
				};
				const extra = ["#0ea5e9", "#ca8a04", "#64748b", "#db2777", "#16a34a"];
				const types = [];
				Object.keys(known).forEach((t) => {
					if (rows.some((d) => d.by_type && d.by_type[t])) types.push(t);
				});
				rows.forEach((d) =>
					Object.keys(d.by_type || {}).forEach((t) => {
						if (!types.includes(t)) types.push(t);
					}),
				);
				const color = {};
				let ei = 0;
				types.forEach((t) => (color[t] = known[t] || extra[ei++ % extra.length]));

				const sorted = [...rows].sort((a, b) => b.headcount - a.headcount);
				const total_amount = sorted.reduce((t, d) => t + (d.amount || 0), 0);
				const max = Math.max(...sorted.map((d) => d.headcount));
				const step = max > 20 ? 5 : max > 8 ? 2 : 1;
				const axis_max = Math.ceil((max + 1) / step) * step;
				const pct = (v) => (v / axis_max) * 100;
				const esc = frappe.utils.escape_html;

				const legend = types
					.map(
						(t) => `<span class="vc-dept-chart__legend-item">
							<i style="background:${color[t]}"></i>${esc(t)}</span>`,
					)
					.join("");

				const bars = sorted
					.map((d) => {
						const segs = types
							.filter((t) => d.by_type && d.by_type[t])
							.map((t) => {
								const v = d.by_type[t];
								const tip = `${t}: ${v.headcount} · ${this.fmt_plain(v.amount)}`;
								return `<div class="vc-dept-chart__seg" style="width:${pct(v.headcount)}%;background:${color[t]}" title="${esc(tip)}">${v.headcount}</div>`;
							})
							.join("");
						const tip = `${d.label}: ${d.headcount} · ${this.fmt_plain(d.amount)}`;
						return `<div class="vc-dept-chart__row" title="${esc(tip)}">
							<div class="vc-dept-chart__label">${esc(d.label)}</div>
							<div class="vc-dept-chart__track">${segs}<span class="vc-dept-chart__total">${d.headcount}</span></div>
							<div class="vc-dept-chart__amount">${this.fmt_plain(d.amount || 0)}</div>
						</div>`;
					})
					.join("");

				let ticks = "";
				for (let v = 0; v <= axis_max; v += step) {
					ticks += `<span style="left:${pct(v)}%">${v}</span>`;
				}

				return `<style>${window.VC_DEPT_CHART_CSS || ""}</style><div class="vc-dept-chart">
					<div class="vc-dept-chart__title">${__("Headcount by department and employment type")}</div>
					<div class="vc-dept-chart__legend">${legend}</div>
					<div class="vc-dept-chart__row vc-dept-chart__row--head"><div class="vc-dept-chart__label">${__("Department")}</div><div class="vc-dept-chart__head-mid">${__("Headcount")}</div><div class="vc-dept-chart__amount">${__("Salary")}</div></div>
					<div class="vc-dept-chart__body" style="--vc-grid:${100 / (axis_max / step)}%">${bars}</div>
					<div class="vc-dept-chart__axis-row"><div class="vc-dept-chart__label"></div><div class="vc-dept-chart__axis">${ticks}</div><div class="vc-dept-chart__amount vc-dept-chart__amount--total">${this.fmt_plain(total_amount)}</div></div>
				</div>`;
			}

			_render_department_kpi_cards(departments) {
				const rows = departments || [];
				if (!rows.length) {
					return `<div class="vc-dept-kpis vc-dept-kpis--empty text-muted">${__(
						"No payroll employees selected",
					)}</div>`;
				}
				const cards = rows
					.map((row, idx) => {
						const tone = idx % 8;
						const short = this._short_department_label(row.label);
						return `<div class="vc-dept-kpi vc-dept-kpi--tone-${tone}" title="${frappe.utils.escape_html(
							row.label,
						)}">
							<div class="vc-dept-kpi__label">${frappe.utils.escape_html(short)}</div>
							<div class="vc-dept-kpi__value">${row.headcount || 0}</div>
							<div class="vc-dept-kpi__hint">${this.fmt_plain(row.amount || 0)} · ${__("Amount")}</div>
						</div>`;
					})
					.join("");
				return `<div class="vc-dept-kpis-wrap">
					<div class="vc-dept-kpis-title">${__("Department wise KPIs")}</div>
					<div class="vc-dept-kpis">${cards}</div>
				</div>`;
			}

			_short_department_label(label) {
				const raw = String(label || "").trim();
				if (!raw) return __("No Department");
				return raw.replace(/\s*-\s*TIF\s*$/i, "").trim() || raw;
			}

			_get_month_kpis_for_display(summary) {
				const raw = (this._data && this._data.month_kpis) || [];
				const start = this._data && this._data.start_date;
				const end = this._data && this._data.end_date;
				const side_merged = this._data.segment !== "field_officer";
				const live_hc = (summary && summary.total_headcount) || 0;
				const live_amt = (summary && summary.total_amount) || 0;

				return raw.map((m) => {
					const parts = m.parts && m.parts.length ? m.parts : [m];
					const part_is_current = (p) =>
						p.is_current || (start && end && p.start_date === start && p.end_date === end);
					const is_current = parts.some(part_is_current);
					const range =
						m.start_date && m.end_date
							? `${frappe.datetime.str_to_user(m.start_date)} – ${frappe.datetime.str_to_user(m.end_date)}`
							: "";
					// Open sheet uses live totals; other runs of the same month use saved totals
					let headcount = 0;
					let amount = 0;
					parts.forEach((p) => {
						const live = part_is_current(p);
						if (!live && is_current) return; // The active card must match the open register.
						headcount += live ? live_hc : p.headcount || 0;
						amount += live ? live_amt : p.amount || 0;
						if (!live && this._include_special) {
							headcount += cint(p.sp_headcount);
							amount += flt(p.sp_amount);
						}
					});
					const notes = (is_current && !side_merged ? [] : parts)
						.filter((p) => p.label && p.label !== __("Main payroll") && parts.length > 1)
						.map((p) => __("incl. {0}: {1}", [p.label, part_is_current(p) ? live_hc : (is_current && side_merged ? summary.side_headcount : p.headcount || 0)]))
						.join(" · ");
					return {
						...m,
						is_current,
						range: notes ? `${range} (${notes})` : range,
						headcount,
						amount,
					};
				});
			}

			sync_remove_select_all() {
				const $all = this.$sheet.find(".vc-remove-cb");
				if (!$all.length) return;
				const all_checked = $all.length === $all.filter(":checked").length;
				this.$sheet.find(".vc-remove-select-all").prop("checked", all_checked);
			}

			_init_payroll_selection() {
				this._payroll_selected = new Set(this._data.payroll_eligible || []);
				this._remove_selected = new Set();
				this._vc_log("init payroll selection", {
					payroll_default_selected: this._payroll_selected.size,
					eligible: (this._data.payroll_eligible || []).length,
					remove_default_selected: 0,
				});
			}

			get_selected_payroll_employees() {
				return this.get_checked_employee_ids();
			}

			set_all_payroll_checkboxes(checked) {
				const self = this;
				this.$sheet.find("tbody tr.vc-emp-row[data-payroll-eligible='1']").each(function () {
					const emp = $(this).data("employee");
					const $cb = $(this).find(".vc-payroll-cb");
					if ($cb.prop("disabled")) return;
					$cb.prop("checked", checked);
					if (checked) {
						self._payroll_selected.add(emp);
					} else {
						self._payroll_selected.delete(emp);
					}
				});
				this.$sheet.find(".vc-side-cb").prop("checked", checked);
				this.sync_payroll_select_all();
				this.update_payroll_panel();
				this.recalc_totals();
			}

			sync_payroll_select_all() {
				const sync = (selector, $items) => {
					const count = $items.filter(":checked").length;
					this.$sheet.find(selector)
						.prop("checked", count > 0 && count === $items.length)
						.prop("indeterminate", count > 0 && count < $items.length);
					return count;
				};
				const $side = this.$sheet.find(".vc-side-cb");
				const selected = sync(".vc-side-select-all", $side);
				this.$sheet.find(".vc-side-count").text(__("{0} of {1} selected", [selected, $side.length]));
				sync(".vc-payroll-select-all", this.$sheet.find(".vc-payroll-cb:not(:disabled), .vc-side-cb"));
			}

			update_payroll_panel() {
				const info = (this._data && this._data.payroll_info) || {};
				const selected = this.get_selected_payroll_employees().length;
				const eligible = this.$sheet.find(".vc-emp-row[data-payroll-eligible='1']").length;
				let status = "";

				if (info.payroll_entry) {
					const pe_link = `<a href="/app/payroll-entry/${encodeURIComponent(info.payroll_entry)}">${frappe.utils.escape_html(info.payroll_entry)}</a>`;
					status = __("Payroll Entry: {0} ({1})", [pe_link, info.payroll_entry_status || ""]);
					if (info.salary_slips_count) {
						status += ` · ${info.salary_slips_count} ${__("salary slip(s)")}`;
						if (info.salary_slips_submitted) {
							status += ` (${info.salary_slips_submitted} ${__("submitted")})`;
						}
					}
					this.$link_pe.attr("href", `/app/payroll-entry/${encodeURIComponent(info.payroll_entry)}`).show();
				} else {
					status = __("No Payroll Entry for this period yet.");
					if (info.salary_slips_count) {
						status += ` ${info.salary_slips_count} ${__("salary slip(s) exist without a linked Payroll Entry.")}`;
					}
					this.$link_pe.hide();
				}

				this.$payroll_status.html(status);
				this.$payroll_count.text(
					__("{0} of {1} eligible employees selected in this run", [selected, eligible]),
				);

				const pe_submitted = cint(info.payroll_entry_docstatus) === 1;
				if (pe_submitted) {
					this.$finalize.prop("disabled", true);
				} else {
					this.update_save_state();
				}
			}

			collect_all_variable_entries() {
				const entries = [];
				const earnings = (this._data && this._data.earnings) || [];
				const deductions = (this._data && this._data.deductions) || [];
				const cols = [...earnings, ...deductions];
				const has_arrear_2 = (this._data?.salary_columns || []).some((c) => c.key === "arrear_2");

				this.$sheet.find("tbody tr.vc-emp-row").each(function () {
					const employee = $(this).data("employee");
					if (!employee) return;
					cols.forEach((col) => {
						const $in = $(this).find(`input[data-key="${col.key}"]`);
						if (!$in.length || $in.prop("readonly")) return;
						entries.push({
							employee,
							component_key: col.key,
							amount: flt($in.val()),
							additional_salary: $in.data("ads") || null,
						});
					});
					if (has_arrear_2) {
						const $arrear = $(this).find('input[data-key="arrear_2"]');
						if ($arrear.length && !$arrear.prop("readonly")) {
							entries.push({
								employee,
								component_key: "arrear_2",
								amount: flt($arrear.val()),
								additional_salary: $arrear.data("ads") || null,
							});
						}
					}
				});
				return entries;
			}

			_row_base_gross($tr) {
				const emp = $tr.attr("data-employee");
				const sal = (emp && this._employee_salary && this._employee_salary[emp]) || {};
				const assignment = flt(sal.assignment_gross);
				const perm = flt(sal.perm_gross);
				const gross = flt(sal.gross_pay);
				if (assignment > 0) return assignment;
				if (perm > 0) return perm;
				if (gross > 0) return gross;
				return (
					flt($tr.attr("data-assignment-gross")) ||
					flt($tr.attr("data-base-gross")) ||
					0
				);
			}

			_row_variable_sums($tr) {
				let earn = 0;
				// Arrear 2 is part of gross pay (_row_arrear_2) — don't count it again as an earning
				$tr.find("input.vc-input[data-type='earning']").not('[data-key="arrear_2"]').each(function () {
					earn += flt($(this).val());
				});
				return { earn };
			}

			_row_total_deduction($tr) {
				let ded = 0;
				$tr.find("input.vc-input[data-type='deduction']").each(function () {
					ded += flt($(this).val());
				});
				return ded;
			}

			recalc_totals() {
				const d = this._data;
				if (!d) return;

				const salary_cols = d.salary_columns || [];
				const earnings = d.earnings || [];
				const deductions = d.deductions || [];

				const empty_salary = {};
				salary_cols.forEach((c) => {
					empty_salary[c.key] = 0;
				});
				const empty_var = {};
				[...earnings, ...deductions].forEach((c) => {
					empty_var[c.key] = 0;
				});

				const empty_payment = { net_pay: 0, payable_amount: 0 };
				const section_acc = {};
				const new_totals = () => ({
					salary: { ...empty_salary }, var: { ...empty_var }, payment: { ...empty_payment }, count: 0,
				});
				const grand = new_totals();
				const add = (acc, salary, amounts, net, payable) => {
					acc.count++;
					for (const key of Object.keys(empty_salary)) acc.salary[key] += flt(salary[key]);
					for (const key of Object.keys(empty_var)) acc.var[key] += flt(amounts[key]);
					acc.payment.net_pay += flt(net);
					acc.payment.payable_amount += payable;
				};
				const summary = {
					sheet_headcount: 0,
					sheet_amount: 0,
					side_headcount: 0,
					side_amount: 0,
					side_run: "",
					sp_headcount: 0,
					sp_amount: 0,
					sp_calculated: 0,
					total_headcount: 0,
					total_amount: 0,
					total_tax: 0,
					by_mode: {},
					by_bank: {},
					by_department: {},
				};

				const self = this;
				this.$sheet.find("tbody tr.vc-emp-row").each(function () {
					const $tr = $(this);
					const section = $tr.data("section");
					const acc = section_acc[section] ||= new_totals();

					const slipNet = flt($tr.attr("data-slip-net"));
					const { baseGross, arrear2, earn, grossPay, projectedGross, projectedDed, projectedNet } =
						self._row_projected_totals($tr);
					const included = $tr.find(".vc-payroll-cb").is(":checked");
					const payable = self.row_payable_amount($tr, projectedNet, true);

					$tr.find(".vc-gross-preview").text(self.fmt_plain(grossPay));
					$tr.find(".vc-ded-preview").text(self.fmt_plain(projectedDed));
					const net_title = __("Gross {0} + Arrear 2 {1} + earnings {2} − deductions {3} = net {4}", [
						self.fmt_plain(baseGross),
						self.fmt_plain(arrear2),
						self.fmt_plain(earn),
						self.fmt_plain(projectedDed),
						self.fmt_plain(projectedNet),
					]);
					$tr.find(".vc-net-final-amt")
						.text(projectedNet ? self.fmt_plain(projectedNet) : "—")
						.toggleClass("vc-net-changed", Math.abs(projectedNet - slipNet) > 0.01)
						.attr("title", net_title);

					$tr.toggleClass("vc-row-included", included);
					$tr.find(".vc-payable-input").toggleClass("is-active", included)
						.toggleClass("text-danger", included && Math.abs(payable - projectedNet) >= 0.005);
					self.update_payable_input($tr, projectedNet);

					if (payable > 0) {
						const department = $tr.attr("data-department") || __("No Department");
						const mode = $tr.find(".vc-payment-mode").val() || "Cheque";
						const amounts = {};
						for (const key of Object.keys(empty_var)) {
							amounts[key] = flt($tr.find(`input[data-key="${key}"]`).val());
						}
						const salary = { gross_pay: grossPay, arrear_2: arrear2, total_deduction: projectedDed };
						add(acc, salary, amounts, projectedNet, payable);
						add(grand, salary, amounts, projectedNet, payable);
						if (self._is_special_education(department) && !$tr.attr("data-saved-payable")) {
							summary.sp_calculated += payable;
						}
						self._add_to_register_summary(summary, {
							department, employment_type: $tr.attr("data-employment-type"), mode,
							bank: mode === "Bank" ? $tr.find(".vc-payment-bank").val() || __("Not set") : __("Cheque"),
							amount: payable, tax: amounts.tax || 0,
						});
					}

					$tr.find("input.vc-input").each(function () {
						$(this).toggleClass("has-value", flt($(this).val()) > 0);
					});
				});

				// Add saved Field Officers payments of the same month (as payroll-portal does)
				const side_total = new_totals();
				this.$sheet.find(".vc-side-row").each((_, row) => {
					const included = row.querySelector(".vc-side-cb").checked;
					row.classList.toggle("vc-row-included", included);
					if (!included) return;
					const r = this._merged_payments[row.dataset.paymentIndex];
					for (const acc of [side_total, grand]) {
						add(acc, this._side_salary(r), r.amounts || {}, r.projected_net_pay, flt(r.payable_amount));
					}
					const mode = r.payment_mode || "Cheque";
					this._add_to_register_summary(summary, {
						department: r.department || __("No Department"),
						employment_type: r.employment_type,
						mode,
						bank: mode === "Bank" ? r.bank_name || __("Not set") : __("Cheque"),
						amount: flt(r.payable_amount),
						tax: flt(r.amounts?.tax),
						side_run: r.run || __("Field Officers"),
					});
				});
				summary.by_mode = Object.values(summary.by_mode).sort((a, b) =>
					a.label.localeCompare(b.label),
				);
				summary.by_bank = Object.values(summary.by_bank).sort((a, b) =>
					a.label.localeCompare(b.label),
				);
				summary.by_department = Object.values(summary.by_department).sort((a, b) =>
					a.label.localeCompare(b.label),
				);
				summary.calculated_net = grand.payment.net_pay;
				summary.difference = summary.total_amount - summary.calculated_net;
				this.render_payroll_register_summary(summary);
				this.render_payment_summary(summary);

				const fmt_salary = (key, val) => {
					if (key === "payment_days") return "—";
					if (key === "perm_gross" || key === "contract_gross") return "—";
					if (key === "arrear_2") return self.fmt_plain(val);
					return self.fmt_plain(val);
				};

				const paid = __("{0} employees · {1} payable", [summary.total_headcount, this.fmt_plain(summary.total_amount)]);
				this.$sheet.find(".vc-paid-count").text(paid);
				const render_total = ($row, acc, title) => {
					$row.find("td:first strong").text(title);
					$row.find("[data-total-group]").each(function () {
						const key = $(this).data("total-key");
						const group = $(this).data("total-group");
						const value = group === "salary" ? fmt_salary(key, acc.salary[key])
							: self.fmt_plain(group === "payment" ? acc.payment[key] : acc.var[key]);
						$(this).find("strong").text(value);
					});
				};
				this.$sheet.find("tbody tr.vc-sec-total").each(function () {
					const acc = section_acc[$(this).data("section")] || new_totals();
					render_total($(this), acc, __("Section Total · {0}", [acc.count]));
				});
				render_total(this.$sheet.find(".vc-side-total"), side_total, __("Section Total · {0}", [side_total.count]));
				render_total(this.$sheet.find(".vc-grand-total"), grand, `${__("Grand Total")} · ${paid}`);
			}

			collect_entries() {
				const entries = [];
				this._dirty.forEach((id) => {
					const [employee, key] = id.split("::");
					const $in = this.$sheet.find(`input[data-employee="${employee}"][data-key="${key}"]`);
					if (!$in.length || $in.prop("readonly")) return;
					entries.push({
						employee,
						component_key: key,
						amount: flt($in.val()),
						additional_salary: $in.data("ads") || null,
					});
				});
				return entries;
			}

			collect_pf_entries() {
				const entries = [];
				const seen = new Set();
				this.$sheet.find("tbody tr.vc-emp-row").each(function () {
					const $tr = $(this);
					const employee = $tr.data("employee");
					if (!employee || seen.has(employee)) return;
					seen.add(employee);
					const $pf = $tr.find('input[data-key="pf"]');
					if (!$pf.length) return;
					entries.push({
						employee,
						component_key: "pf",
						amount: flt($pf.val()),
						additional_salary: $pf.data("ads") || null,
					});
				});
				return entries;
			}

			save_batches(entries, batch_size = 15) {
				const batches = [];
				for (let i = 0; i < entries.length; i += batch_size) {
					batches.push(entries.slice(i, i + batch_size));
				}

				const totals = { created: 0, updated: 0, cancelled: 0, skipped: 0, errors: [] };
				let batch_index = 0;
				const self = this;

				const run_next = () => {
					if (batch_index >= batches.length) {
						frappe.hide_progress();
						const msg = __("Saved: {0} created, {1} updated, {2} removed, {3} skipped", [
							totals.created,
							totals.updated,
							totals.cancelled,
							totals.skipped,
						]);
						if (totals.errors.length) {
							frappe.msgprint({
								title: __("Save completed with errors"),
								message: msg + "<br><br>" + totals.errors.slice(0, 20).join("<br>"),
								indicator: "orange",
							});
						} else {
							frappe.show_alert({ message: msg, indicator: "green" }, 8);
						}
						self._dirty.clear();
						self.load_sheet();
						return;
					}

					frappe.show_progress(
						__("Saving Additional Salary"),
						batch_index,
						batches.length,
						__("Batch {0} of {1}", [batch_index + 1, batches.length]),
					);

					frappe.call({
						method: "tif_customization.tif_customization.page.variable_components.variable_components.save_variable_components",
						args: {
							company: self.$company.val(),
							payroll_date: self._data.payroll_date,
							entries: JSON.stringify(batches[batch_index]),
						},
						timeout: 120,
						callback: (r) => {
							const m = r.message || {};
							totals.created += m.created || 0;
							totals.updated += m.updated || 0;
							totals.cancelled += m.cancelled || 0;
							totals.skipped += m.skipped || 0;
							if (m.errors && m.errors.length) {
								totals.errors = totals.errors.concat(m.errors);
							}
							batch_index += 1;
							run_next();
						},
						error: (r) => {
							frappe.hide_progress();
							let msg = __("Save failed (network timeout or server error). Try fewer rows or reload and save again.");
							if (r && r.message) msg += "<br><br>" + r.message;
							frappe.msgprint({ title: __("Save failed"), message: msg, indicator: "red" });
						},
					});
				};

				run_next();
			}
		};

	page.variable_components = new window.VariableComponentsPage(page);
	page.variable_components.make();
};

function flt(v) {
	return parseFloat(v) || 0;
}

function cint(v) {
	return parseInt(v, 10) || 0;
}
