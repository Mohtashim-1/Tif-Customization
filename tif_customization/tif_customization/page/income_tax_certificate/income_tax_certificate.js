frappe.pages["income-tax-certificate"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Income Tax Certificate"),
		single_column: true,
	});
	wrapper.itc = new IncomeTaxCertificatePage(page);
};

class IncomeTaxCertificatePage {
	constructor(page) {
		this.page = page;
		this.api = "tif_customization.tif_customization.page.income_tax_certificate.income_tax_certificate";
		this.data = null;
		this.selected = new Set();
		this.current = null;
		this.issue_date = frappe.datetime.get_today();
		this.copy_type = "Original";
		this.$body = $('<div class="itc"></div>').appendTo(page.main);
		this.$body.html(`<div class="itc-empty">${__("Loading...")}</div>`);
		this.call("get_defaults").then((d) => this.init(d));
	}

	call(method, args = {}, freeze = false) {
		return new Promise((resolve, reject) => {
			frappe.call({
				method: `${this.api}.${method}`,
				args,
				freeze,
				callback: (r) => resolve(r.message),
				error: reject,
			});
		});
	}

	esc(v) {
		return frappe.utils.escape_html(v == null ? "" : String(v));
	}

	fmt(v) {
		return Number(v || 0).toLocaleString("en-US", { maximumFractionDigits: 0 });
	}

	init(d) {
		this.company = d.company;
		this.employees = d.employees;
		this.fiscal_year = d.fiscal_year;
		this.f_year = this.page.add_field({
			fieldname: "fiscal_year",
			label: __("Fiscal Year"),
			fieldtype: "Select",
			options: d.fiscal_years.join("\n"),
			default: d.fiscal_year,
			change: () => {
				const v = this.f_year.get_value();
				if (!v || v === this.fiscal_year) return;
				this.fiscal_year = v;
				this.selected.clear();
				this.load();
			},
		});
		this.f_search = this.page.add_field({
			fieldname: "search",
			label: __("Search name, code or CNIC"),
			fieldtype: "Data",
			change: () => this.current || this.render_list(),
		});
		this.f_search.$input.on("input", () => {
			if (!this.current && this.data) this.render_rows();
		});
		this.f_all = this.page.add_field({
			fieldname: "include_untaxed",
			label: __("Include employees with no tax"),
			fieldtype: "Check",
			change: () => this.load(),
		});
		$(this.f_all.wrapper).add(this.f_search.wrapper).removeClass("col-md-2").addClass("col-md-3");

		this.page.add_inner_button(__("Deposit / CPR Details"), () => this.edit_deposits());
		this.page.add_inner_button(__("Add Employee Manually"), () => this.add_employee());
		this.page.add_menu_item(__("Certificate Settings"), () => this.edit_settings());
		this.page.add_menu_item(__("Export to Excel"), () => this.export());
		this.page.add_menu_item(__("Refresh"), () => this.load());
		this.load();
	}

	args(extra = {}) {
		return { fiscal_year: this.fiscal_year, company: this.company, ...extra };
	}

	load() {
		const token = (this.token = (this.token || 0) + 1);
		if (!this.current) this.$body.html(`<div class="itc-empty">${__("Loading...")}</div>`);
		return this.call("get_report", this.args({ include_untaxed: this.f_all.get_value() ? 1 : 0 })).then((data) => {
			if (token !== this.token) return;
			this.data = data;
			const ids = new Set(data.rows.map((r) => r.employee));
			this.selected.forEach((id) => ids.has(id) || this.selected.delete(id));
			return this.current ? this.open(this.current.employee) : this.render_list();
		});
	}

	visible_rows() {
		const q = (this.f_search.$input.val() || "").trim().toLowerCase();
		if (!q) return this.data.rows;
		return this.data.rows.filter((r) =>
			[r.employee_name, r.name_on_certificate, r.employee_code, r.employee, r.cnic, r.department, r.serial_no]
				.join(" ")
				.toLowerCase()
				.includes(q)
		);
	}

	toggle_filters(show) {
		$(this.f_search.wrapper).toggle(show);
		$(this.f_all.wrapper).toggle(show);
	}

	set_list_action() {
		const n = this.selected.size;
		this.page.set_primary_action(n ? __("Print Selected ({0})", [n]) : __("Print All"), () => {
			const ids = n ? [...this.selected] : this.visible_rows().filter((r) => r.tax > 0).map((r) => r.employee);
			if (!ids.length) return frappe.msgprint(__("There are no certificates to print."));
			this.bulk_print(ids);
		});
	}

	render_list() {
		if (!this.data) return;
		this.current = null;
		this.toggle_filters(true);
		this.page.clear_secondary_action();
		this.set_list_action();
		const { rows, missing_months, settings, deposits } = this.data;
		const total = rows.reduce((a, r) => a + r.tax, 0);
		const taxed = rows.filter((r) => r.tax > 0).length;
		const no_cpr = deposits.filter((d) => d.tax > 0 && !d.cpr_no);
		const missing = rows.some((r) => r.missing_cpr > 0);

		let notes = "";
		if (missing_months.length) {
			notes += `<div class="itc-note">${__("No payroll is saved in the ERP for {0}. Use <b>Edit</b> on an employee to enter those months manually.", [this.esc(missing_months.join(", "))])}</div>`;
		}
		if (missing && no_cpr.length) {
			notes += `<div class="itc-note">${__("Deposit date and CPR number are missing for {0}.", [this.esc(no_cpr.map((d) => d.month_label).join(", "))])} <a data-act="deposits">${__("Enter deposit details")}</a></div>`;
		}
		if (!settings.signatory_name) {
			notes += `<div class="itc-note">${__("The signatory name and title will print blank.")} <a data-act="settings">${__("Set signatory")}</a></div>`;
		}

		this.$body.html(`
			<div class="itc-summary">
				<div class="itc-stat"><div class="lbl">${__("Employees with tax deducted")}</div><div class="val">${taxed}</div></div>
				<div class="itc-stat"><div class="lbl">${__("Total tax deducted")}</div><div class="val">Rs ${this.fmt(total)}</div></div>
				<div class="itc-stat"><div class="lbl">${__("Gross amount basis")}</div><div class="val" style="font-size:15px;line-height:28px">${this.esc(settings.gross_basis)}</div></div>
			</div>
			${notes}
			<div class="itc-rows"></div>`);
		this.$body.find('[data-act="deposits"]').on("click", () => this.edit_deposits());
		this.$body.find('[data-act="settings"]').on("click", () => this.edit_settings());
		this.render_rows();
	}

	render_rows() {
		const $rows = this.$body.find(".itc-rows");
		const rows = this.visible_rows();
		if (!rows.length) {
			$rows.html(`<div class="itc-empty">${this.data.rows.length ? __("No employee matches your search.") : __("No income tax deductions found for {0}.", [this.esc(this.fiscal_year)])}</div>`);
			return;
		}
		const all = rows.every((r) => this.selected.has(r.employee));
		$rows.html(`<div class="itc-wrap"><table>
			<thead><tr>
				<th style="width:32px"><input type="checkbox" data-all ${all ? "checked" : ""} aria-label="${__("Select all")}"></th>
				<th>${__("Code")}</th><th>${__("Employee")}</th><th>${__("CNIC")}</th><th>${__("S. No.")}</th>
				<th class="num">${__("Months")}</th><th class="num">${__("Gross Amount")}</th><th class="num">${__("Tax Deducted")}</th>
				<th>${__("CPR")}</th><th></th>
			</tr></thead>
			<tbody>${rows
				.map(
					(r) => `<tr data-emp="${this.esc(r.employee)}">
				<td><input type="checkbox" data-pick ${this.selected.has(r.employee) ? "checked" : ""} aria-label="${__("Select")}"></td>
				<td style="white-space:nowrap">${this.esc(r.employee_code)}</td>
				<td>${this.esc(r.name_on_certificate)}${r.has_manual ? `<span class="tag">${__("Manual")}</span>` : ""}${r.status !== "Active" ? `<span class="tag">${this.esc(r.status)}</span>` : ""}
					<div class="muted">${this.esc(r.department)}</div></td>
				<td style="white-space:nowrap">${r.cnic ? this.esc(r.cnic) : `<span class="warn">${__("Missing")}</span>`}</td>
				<td>${this.esc(r.serial_no)}</td>
				<td class="num">${r.tax_months}</td>
				<td class="num">${this.fmt(r.gross)}${r.gross_overridden ? `<span class="tag">${__("Edited")}</span>` : ""}</td>
				<td class="num"><b>${this.fmt(r.tax)}</b></td>
				<td style="white-space:nowrap">${r.missing_cpr ? `<span class="warn">${__("{0} missing", [r.missing_cpr])}</span>` : r.tax ? __("Complete") : ""}</td>
				<td class="num"><button class="btn btn-xs btn-default" data-edit>${__("Edit")}</button></td>
			</tr>`
				)
				.join("")}</tbody>
			<tfoot><tr><td colspan="6">${__("Total")}</td>
				<td class="num">${this.fmt(rows.reduce((a, r) => a + r.gross, 0))}</td>
				<td class="num">${this.fmt(rows.reduce((a, r) => a + r.tax, 0))}</td><td colspan="2"></td></tr></tfoot>
		</table></div>`);

		$rows.find("[data-all]").on("change", (e) => {
			rows.forEach((r) => (e.target.checked ? this.selected.add(r.employee) : this.selected.delete(r.employee)));
			this.render_rows();
			this.set_list_action();
		});
		$rows.find("tbody tr").on("click", (e) => {
			const id = $(e.currentTarget).attr("data-emp");
			const $t = $(e.target);
			if ($t.is("[data-pick]")) {
				e.target.checked ? this.selected.add(id) : this.selected.delete(id);
				$rows.find("[data-all]").prop("checked", rows.every((r) => this.selected.has(r.employee)));
				this.set_list_action();
			} else if ($t.is("[data-edit]")) {
				this.edit_employee(this.data.rows.find((r) => r.employee === id));
			} else {
				this.open(id);
			}
		});
	}

	certificate_html(ids) {
		return this.call(
			"get_certificate_html",
			this.args({ employees: JSON.stringify(ids), issue_date: this.issue_date, copy_type: this.copy_type }),
			ids.length > 1
		);
	}

	open(employee) {
		const known = this.data.rows.find((r) => r.employee === employee);
		const get = known ? Promise.resolve(known) : this.call("get_employee", this.args({ employee }));
		return get.then((row) => {
			this.current = row;
			this.toggle_filters(false);
			this.page.set_primary_action(__("Print / Save PDF"), () => this.print_frame(this.$body.find("iframe")[0]));
			this.page.set_secondary_action(__("Back to List"), () => this.render_list());
			const warn = [];
			if (!row.tax) warn.push(__("No tax has been deducted for this employee in {0}.", [this.esc(this.fiscal_year)]));
			if (row.missing_cpr) warn.push(__("CPR number is missing for {0} month(s).", [row.missing_cpr]));
			if (!row.cnic) warn.push(__("CNIC is missing on the employee record."));
			this.$body.html(`
				<div class="itc-bar">
					<div class="grow"><div style="font-weight:600;font-size:15px">${this.esc(row.name_on_certificate)}</div>
						<div class="muted">${this.esc(row.employee_code)} · ${this.esc(this.fiscal_year)}</div></div>
					<label>${__("Date of issue")}<input type="date" class="form-control" data-issue value="${this.esc(this.issue_date)}"></label>
					<label>${__("Copy")}<select class="form-control" data-copy>
						<option ${this.copy_type === "Original" ? "selected" : ""}>Original</option>
						<option ${this.copy_type === "Duplicate" ? "selected" : ""}>Duplicate</option></select></label>
					<button class="btn btn-sm btn-default" data-edit>${__("Edit Details")}</button>
				</div>
				${warn.length ? `<div class="itc-note">${warn.join(" ")}</div>` : ""}
				<iframe class="itc-frame" title="${__("Certificate preview")}"></iframe>`);
			this.$body.find("[data-issue]").on("change", (e) => {
				if (!e.target.value) return;
				this.issue_date = e.target.value;
				this.refresh_preview();
			});
			this.$body.find("[data-copy]").on("change", (e) => {
				this.copy_type = e.target.value;
				this.refresh_preview();
			});
			this.$body.find("[data-edit]").on("click", () => this.edit_employee(this.current));
			window.scrollTo(0, 0);
			return this.refresh_preview();
		});
	}

	refresh_preview() {
		const frame = this.$body.find("iframe")[0];
		const token = (this.ptoken = (this.ptoken || 0) + 1);
		frame.dataset.ready = "";
		return this.certificate_html([this.current.employee]).then((html) => {
			if (token !== this.ptoken) return;
			frame.onload = () => {
				frame.dataset.ready = "1";
				const doc = frame.contentDocument;
				const avail = frame.clientWidth - 24;
				if (avail < 794) doc.body.style.zoom = Math.max(0.35, avail / 794).toFixed(3);
				frame.style.height = doc.documentElement.scrollHeight + 4 + "px";
			};
			frame.srcdoc = html;
		});
	}

	print_frame(frame) {
		if (!frame || !frame.dataset.ready) {
			frappe.show_alert({ message: __("The certificate is still loading."), indicator: "orange" });
			return;
		}
		const win = frame.contentWindow;
		const doc = win.document;
		const zoom = doc.body.style.zoom;
		const title = document.title;
		doc.body.style.zoom = "";
		document.title = doc.title;
		const restore = () => {
			doc.body.style.zoom = zoom;
			document.title = title;
		};
		win.addEventListener("afterprint", restore, { once: true });
		win.focus();
		win.print();
		setTimeout(restore, 1000);
	}

	bulk_print(ids) {
		const d = new frappe.ui.Dialog({
			title: __("Print {0} Certificate(s)", [ids.length]),
			fields: [
				{ fieldname: "issue_date", fieldtype: "Date", label: __("Date of issue"), reqd: 1, default: this.issue_date },
				{ fieldname: "copy_type", fieldtype: "Select", label: __("Copy"), options: "Original\nDuplicate", default: this.copy_type },
			],
			primary_action_label: __("Print"),
			primary_action: (v) => {
				this.issue_date = v.issue_date;
				this.copy_type = v.copy_type || "Original";
				d.hide();
				this.certificate_html(ids).then((html) => {
					$("#itc-print-frame").remove();
					const frame = $('<iframe id="itc-print-frame" style="position:fixed;left:-10000px;top:0;width:820px;height:1200px;border:0" aria-hidden="true" tabindex="-1"></iframe>').appendTo("body")[0];
					frame.onload = () => {
						frame.dataset.ready = "1";
						this.print_frame(frame);
					};
					frame.srcdoc = html;
				});
			},
		});
		d.show();
	}

	export() {
		const q = new URLSearchParams(this.args({ include_untaxed: this.f_all.get_value() ? 1 : 0 }));
		window.open(`/api/method/${this.api}.download_excel?${q}`);
	}

	input(field, value, type = "text", placeholder = "") {
		const cls = type === "number" ? "form-control num" : "form-control";
		const extra = type === "number" ? 'min="0" step="1"' : 'maxlength="140"';
		return `<input class="${cls}" type="${type}" data-f="${field}" value="${this.esc(value)}" placeholder="${this.esc(placeholder)}" ${extra}>`;
	}

	read_row(tr) {
		const out = {};
		$(tr).find("[data-f]").each((i, el) => (out[el.dataset.f] = el.value.trim()));
		return out;
	}

	edit_deposits() {
		if (!this.data) return;
		const d = new frappe.ui.Dialog({
			title: __("Deposit / CPR Details · {0}", [this.fiscal_year]),
			size: "extra-large",
			fields: [{ fieldname: "grid", fieldtype: "HTML" }],
			primary_action_label: __("Save"),
			primary_action: () => {
				const deposits = d.fields_dict.grid.$wrapper
					.find("tbody tr")
					.toArray()
					.map((tr) => ({ month: tr.dataset.month, ...this.read_row(tr) }));
				this.call("save_deposits", this.args({ deposits: JSON.stringify(deposits) }), true).then(() => {
					d.hide();
					frappe.show_alert({ message: __("Deposit details saved"), indicator: "green" });
					this.load();
				});
			},
		});
		d.fields_dict.grid.$wrapper.html(`
			<p class="text-muted">${__("Enter these once per salary month. They appear on every employee's certificate for that month.")}</p>
			<div class="itc-grid-wrap"><table class="itc-grid"><thead><tr>
				<th>${__("Salary Month")}</th><th class="num">${__("Tax Deducted")}</th><th>${__("Date of Deposit")}</th>
				<th>${__("SBP/NBP/Treasury")}</th><th>${__("Branch/City")}</th><th style="width:28%">${__("Challan/Treasury No/CPR No.")}</th>
			</tr></thead><tbody>${this.data.deposits
				.map(
					(m) => `<tr data-month="${m.month}"><td>${this.esc(m.month_label)}</td><td class="num">${m.tax ? this.fmt(m.tax) : '<span class="muted">-</span>'}</td>
				<td>${this.input("deposit_date", m.deposit_date, "date")}</td><td>${this.input("deposit_bank", m.deposit_bank)}</td>
				<td>${this.input("branch_city", m.branch_city)}</td><td>${this.input("cpr_no", m.cpr_no)}</td></tr>`
				)
				.join("")}</tbody></table></div>`);
		d.show();
	}

	add_employee() {
		if (!this.data) return;
		frappe.prompt(
			[{ fieldname: "employee", fieldtype: "Autocomplete", options: this.employees, label: __("Employee"), reqd: 1 }],
			(v) => {
				if (!this.employees.some((e) => e.value === v.employee)) {
					frappe.msgprint(__("Select an employee from the list."));
					return;
				}
				this.call("get_employee", this.args({ employee: v.employee }), true).then((row) => this.edit_employee(row));
			},
			__("Add Employee Manually"),
			__("Continue")
		);
	}

	edit_employee(row) {
		const o = row.overrides;
		const shared = Object.fromEntries(this.data.deposits.map((m) => [m.month, m]));
		const lines = [];
		this.data.deposits.forEach((m) => {
			const found = row.months.filter((x) => x.month === m.month);
			if (!found.length) lines.push({ month: m.month, gross: "", tax: "", manual: false, source: "" });
			found.forEach((x) =>
				lines.push({
					month: m.month, gross: x.gross, tax: x.tax, manual: x.source === "Manual", source: x.source, ...x.own,
				})
			);
		});

		const d = new frappe.ui.Dialog({
			title: `${row.employee_name} · ${this.fiscal_year}`,
			size: "extra-large",
			fields: [
				{ fieldname: "serial_no", fieldtype: "Data", label: __("S. No."), default: o.serial_no },
				{ fieldname: "gross_amount", fieldtype: "Int", label: __("Gross Amount Override"), default: Math.round(o.gross_amount || 0), description: __("Leave 0 to use the monthly total below.") },
				{ fieldtype: "Column Break" },
				{ fieldname: "period_from", fieldtype: "Date", label: __("Period From"), default: o.period_from },
				{ fieldname: "period_to", fieldtype: "Date", label: __("Period To"), default: o.period_to, description: __("Leave blank for the full fiscal year.") },
				{ fieldtype: "Column Break" },
				{ fieldname: "name_on_certificate", fieldtype: "Data", label: __("Name on Certificate"), default: o.name_on_certificate, placeholder: row.employee_name },
				{ fieldname: "address_on_certificate", fieldtype: "Data", label: __("Address on Certificate"), default: o.address_on_certificate, placeholder: row.address, length: 500 },
				{ fieldname: "vide", fieldtype: "Data", label: __("Vide"), default: o.vide },
				{ fieldtype: "Section Break" },
				{ fieldname: "grid", fieldtype: "HTML" },
			],
			primary_action_label: __("Save"),
			primary_action: (v) => {
				sync();
				const entries = lines.filter((l) => l.manual);
				this.call("save_employee", { fiscal_year: this.fiscal_year, employee: row.employee, values: JSON.stringify({ ...v, entries }) }, true).then(() => {
					d.hide();
					frappe.show_alert({ message: __("Certificate details saved"), indicator: "green" });
					this.load();
				});
			},
		});
		const $g = d.fields_dict.grid.$wrapper;

		const sync = () => $g.find("tbody tr").each((i, tr) => Object.assign(lines[i], this.read_row(tr)));
		const totals = () => {
			sync();
			const sum = (k) => lines.reduce((a, l) => a + Number(l[k] || 0), 0);
			$g.find("[data-tg]").text(this.fmt(sum("gross")));
			$g.find("[data-tt]").text(this.fmt(sum("tax")));
		};
		const draw = () => {
			$g.html(`<p class="text-muted small">${__("Changing a month saves it as a manual entry for this employee. Grey deposit details come from Deposit / CPR Details. Use + to split a month across more than one CPR.")}</p>
			<div class="itc-grid-wrap"><table class="itc-grid"><thead><tr>
				<th>${__("Month")}</th><th>${__("Gross")}</th><th>${__("Tax")}</th><th>${__("Date of Deposit")}</th>
				<th>${__("SBP/NBP/Treasury")}</th><th>${__("Branch/City")}</th><th style="width:22%">${__("CPR No.")}</th><th></th>
			</tr></thead><tbody>${lines
				.map((l, i) => {
					const s = shared[l.month];
					const first = !i || lines[i - 1].month !== l.month;
					return `<tr data-i="${i}" class="${l.manual ? "manual" : ""}">
					<td>${this.esc(s.month_label)}<div class="muted" data-src>${l.manual ? __("Manual") : this.esc(l.source || __("No payroll"))}</div></td>
					<td>${this.input("gross", l.gross, "number")}</td><td>${this.input("tax", l.tax, "number")}</td>
					<td>${this.input("deposit_date", l.deposit_date || "", "date")}${s.deposit_date ? `<div class="muted">${this.esc(frappe.datetime.str_to_user(s.deposit_date))}</div>` : ""}</td>
					<td>${this.input("deposit_bank", l.deposit_bank || "", "text", s.deposit_bank)}</td>
					<td>${this.input("branch_city", l.branch_city || "", "text", s.branch_city)}</td>
					<td>${this.input("cpr_no", l.cpr_no || "", "text", s.cpr_no)}</td>
					<td style="white-space:nowrap">${first ? `<button class="btn btn-xs btn-default" data-add title="${__("Add another row for this month")}">+</button>` : ""}
					<button class="btn btn-xs btn-default" data-reset title="${__("Clear manual entry")}" style="${l.manual ? "" : "display:none"}">${__("Clear")}</button></td></tr>`;
				})
				.join("")}</tbody>
			<tfoot><tr><td><b>${__("Total")}</b></td><td class="num"><b data-tg></b></td><td class="num"><b data-tt></b></td><td colspan="5"></td></tr></tfoot></table></div>`);
			totals();
		};
		$g.on("input change", "input", (e) => {
			const $tr = $(e.target).closest("tr");
			lines[$tr.data("i")].manual = true;
			$tr.addClass("manual").find("[data-src]").text(__("Manual"));
			$tr.find("[data-reset]").show();
			totals();
		});
		$g.on("click", "[data-add]", (e) => {
			sync();
			const i = $(e.target).closest("tr").data("i");
			lines[i].manual = true;
			lines.splice(i + 1, 0, { month: lines[i].month, gross: "", tax: "", manual: true, source: "Manual" });
			draw();
		});
		$g.on("click", "[data-reset]", (e) => {
			sync();
			const i = $(e.target).closest("tr").data("i");
			const month = lines[i].month;
			if (lines.filter((l) => l.month === month).length > 1) lines.splice(i, 1);
			else lines[i] = { month, gross: "", tax: "", manual: false, source: __("Payroll value after saving") };
			draw();
		});
		draw();
		d.show();
	}

	edit_settings() {
		if (!this.data) return;
		const s = this.data.settings;
		const f = (fieldname, label, fieldtype = "Data", extra = {}) => ({ fieldname, label: __(label), fieldtype, default: s[fieldname], ...extra });
		const d = new frappe.ui.Dialog({
			title: __("Certificate Settings"),
			size: "large",
			fields: [
				f("company_name", "Company Name", "Data", { reqd: 1 }),
				f("company_address", "Company Address"),
				f("company_ntn", "Company NTN"),
				f("signatory_name", "Signatory Name"),
				f("signatory_title", "Signatory Title"),
				{ fieldtype: "Column Break" },
				f("tax_section", "Under Section", "Data", { reqd: 1 }),
				f("nature", "On Account Of", "Data", { reqd: 1 }),
				f("gross_basis", "Gross Amount Basis", "Select", {
					options: "Gross Salary + Arrears\nGross Salary + Arrears + Bonus\nGross Salary + All Allowances",
					reqd: 1,
					description: __("Reimbursements are never included."),
				}),
				f("deposit_date_format", "Date of Deposit Format", "Select", { options: "Month, Year\nFull Date", description: __("Month, Year prints as January, 2026.") }),
				f("show_employee_address", "Print employee address", "Check"),
				f("show_letterhead", "Print letterhead", "Check", { description: __("Untick for pre-printed letterhead paper.") }),
			],
			primary_action_label: __("Save"),
			primary_action: (v) => {
				const values = {};
				Object.keys(s).forEach((k) => (values[k] = v[k] == null ? "" : v[k]));
				this.call("save_settings", { values: JSON.stringify(values) }, true).then(() => {
					d.hide();
					frappe.show_alert({ message: __("Settings saved"), indicator: "green" });
					this.load();
				});
			},
		});
		d.show();
	}
}
