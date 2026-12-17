const SC_API = "tif_customization.tif_customization.page.school_certificate.school_certificate";

frappe.pages["school-certificate"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Mission Partner School Certificate"),
		single_column: true,
	});
	new SchoolCertificatePage(page);
};

class SchoolCertificatePage {
	constructor(page) {
		this.page = page;
		this.rows = [];
		this.make_filters();
		this.make_body();
		this.page.set_secondary_action(__("Refresh"), () => this.load());
		this.load();
	}

	make_filters() {
		const reload = () => this.load();
		// Same window as SME Summary outcome cards: 1 July of current fiscal year → today
		const today = frappe.datetime.str_to_obj(frappe.datetime.get_today());
		const fy_year = today.getMonth() >= 6 ? today.getFullYear() : today.getFullYear() - 1;
		this.f = {
			search: this.page.add_field({
				fieldname: "search",
				label: __("Search School"),
				fieldtype: "Data",
				change: frappe.utils.debounce(reload, 400),
			}),
			province: this.page.add_field({
				fieldname: "province",
				label: __("Province"),
				fieldtype: "Select",
				options: [""],
				change: reload,
			}),
			city: this.page.add_field({
				fieldname: "city",
				label: __("City"),
				fieldtype: "Data",
				change: frappe.utils.debounce(reload, 400),
			}),
			visit_period: this.page.add_field({
				fieldname: "visit_period",
				label: __("Visit Period"),
				fieldtype: "DateRange",
				default: [`${fy_year}-07-01`, frappe.datetime.get_today()],
				change: reload,
			}),
			eligible_only: this.page.add_field({
				fieldname: "eligible_only",
				label: __("Eligible only"),
				fieldtype: "Check",
				default: 1,
				change: reload,
			}),
		};
		this.f.visit_period.$wrapper.attr("title", __("Visit Period (same as SME Summary: 1 July → today)"));
	}

	period() {
		const v = this.f.visit_period.get_value() || [];
		return { from_date: v[0] || "", to_date: v[1] || "" };
	}

	make_body() {
		this.$body = $(`
			<div class="school-cert-page" style="padding: 8px 0 24px;">
				<style>
					.school-cert-page .sc-summary { display:flex; gap:12px; flex-wrap:wrap; margin-bottom:12px; }
					.school-cert-page .sc-card { background:var(--card-bg); border:1px solid var(--border-color); border-radius:8px; padding:10px 16px; min-width:170px; }
					.school-cert-page .sc-card .lbl { font-size:11px; color:var(--text-muted); text-transform:uppercase; letter-spacing:.03em; }
					.school-cert-page .sc-card .val { font-size:20px; font-weight:700; }
					.school-cert-page table { width:100%; }
					.school-cert-page th { position:sticky; top:0; background:var(--subtle-fg); z-index:1; white-space:nowrap; }
					.school-cert-page td, .school-cert-page th { vertical-align:middle !important; font-size:12px; }
					.school-cert-page .sc-pill { display:inline-block; padding:1px 7px; margin:1px 2px; border-radius:10px; font-size:10.5px; background:var(--bg-light-gray); }
					.school-cert-page .sc-pill.QPS { background:#e3f1ec; color:#0d5c46; }
					.school-cert-page .sc-pill.TPS { background:#e8eefb; color:#28407a; }
					.school-cert-page .sc-pill.CEE { background:#fbf0e1; color:#8a5a12; }
					.school-cert-page .sc-scroll { max-height:65vh; overflow:auto; border:1px solid var(--border-color); border-radius:8px; }
					.school-cert-page tr.sc-off { color:var(--text-muted); }
				</style>
				<div class="sc-summary"></div>
				<div class="sc-scroll"><table class="table table-hover table-sm mb-0">
					<thead><tr>
						<th>${__("Certificate No")}</th>
						<th>${__("School")}</th>
						<th>${__("Bucket")}</th>
						<th>${__("City")}</th>
						<th>${__("Province")}</th>
						<th>${__("Running Programs")}</th>
						<th>${__("Last Visit")}</th>
						<th style="width:110px"></th>
					</tr></thead>
					<tbody></tbody>
				</table></div>
			</div>
		`).appendTo(this.page.main);

		this.$body.on("click", ".sc-one", (e) => {
			const button = e.currentTarget;
			const school = decodeURIComponent(button.dataset.school);
			this.download(button, this.rows.find((row) => row.school === school));
		});
	}

	values() {
		const v = {};
		Object.keys(this.f).forEach((k) => (v[k] = this.f[k].get_value()));
		return v;
	}

	load() {
		const v = this.values();
		frappe.call({
			method: `${SC_API}.get_schools`,
			args: {
				search: v.search,
				province: v.province,
				city: v.city,
				...this.period(),
				eligible_only: v.eligible_only ? 1 : 0,
			},
			freeze: !this.loaded,
			callback: (r) => {
				const d = r.message || {};
				this.loaded = true;
				this.rows = d.rows || [];
				this.totals = d;
				const current = this.f.province.get_value();
				this.f.province.df.options = [""].concat(d.provinces || []);
				this.f.province.refresh();
				this.f.province.set_value(current || "");
				this.render_rows();
			},
		});
	}

	render_summary() {
		const t = this.totals || {};
		const card = (lbl, val) => `<div class="sc-card"><div class="lbl">${lbl}</div><div class="val">${val}</div></div>`;
		this.$body.find(".sc-summary").html(
			card(__("Active Schools"), t.active || 0) +
				card(__("Active New"), t.active_new || 0) +
				card(__("Model 0 (No Program)"), t.model_0 || 0) +
				card(__("Total Schools"), t.total_schools || 0) +
				card(__("Eligible (program running)"), t.total_eligible || 0) +
				card(__("Showing"), this.rows.length)
		);
	}

	render_rows() {
		const esc = frappe.utils.escape_html;
		const html = this.rows
			.map((r) => {
				const key = encodeURIComponent(r.school);
				const pills = r.running.length
					? r.running.map((p) => `<span class="sc-pill ${p.dept}">${esc(p.label)}</span>`).join("")
					: `<span class="text-muted">${__("No program running")}</span>`;
				return `<tr class="${r.eligible ? "" : "sc-off"}">
					<td class="sc-number" style="white-space:nowrap">${esc(r.certificate_no || __("Not issued"))}</td>
					<td>${
						r.customer
							? `<a href="/app/customer/${encodeURIComponent(r.customer)}" target="_blank">${esc(r.school_label)}</a>`
							: esc(r.school_label)
					}</td>
					<td><span class="indicator-pill ${{ Active: "green", "Active New": "blue" }[r.bucket] || "gray"}">${esc(__(r.bucket))}</span></td>
					<td>${esc(r.city || "")}</td>
					<td>${esc(r.province || "")}</td>
					<td>${pills}</td>
					<td style="white-space:nowrap">${r.last_visit ? frappe.datetime.str_to_user(r.last_visit) : ""}</td>
					<td>${r.eligible ? `<button class="btn btn-xs btn-default sc-one" data-school="${key}">${frappe.utils.icon("download", "xs")} ${__("PDF")}</button>` : ""}</td>
				</tr>`;
			})
			.join("");
		this.$body
			.find("tbody")
			.html(html || `<tr><td colspan="8" class="text-center text-muted py-4">${__("No schools found")}</td></tr>`);
		this.render_summary();
	}

	async download(button, row) {
		button.disabled = true;
		try {
			const response = await fetch(`/api/method/${SC_API}.download_certificates`, {
				method: "POST",
				headers: { "X-Frappe-CSRF-Token": frappe.csrf_token },
				body: new URLSearchParams({
					schools: JSON.stringify([row.school]),
					...this.period(),
				}),
			});
			const number = response.headers.get("X-Certificate-Number");
			if (!response.ok || !number) {
				throw new Error(`Certificate download failed (HTTP ${response.status})`);
			}

			const url = URL.createObjectURL(await response.blob());
			const link = document.createElement("a");
			link.href = url;
			link.download = `Mission Partner Certificate - ${number} - ${row.school_label}.pdf`.replace(/\//g, "-");
			document.body.appendChild(link);
			link.click();
			link.remove();
			setTimeout(() => URL.revokeObjectURL(url), 1000);

			row.certificate_no = number;
			$(button).closest("tr").find(".sc-number").text(number);
		} catch (error) {
			frappe.msgprint(__("Could not download the certificate. Please refresh the page and try again."));
		} finally {
			button.disabled = false;
		}
	}
}
