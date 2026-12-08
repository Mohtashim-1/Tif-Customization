const LMS_DASH_API = "tif_customization.tif_customization.page.lms_user_dashboard.lms_user_dashboard";

frappe.pages["lms-user-dashboard"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("LMS User Dashboard"),
		single_column: true,
	});
	wrapper.lms_dashboard = new LMSUserDashboard(page);
};

frappe.pages["lms-user-dashboard"].on_page_show = function (wrapper) {
	wrapper.lms_dashboard && wrapper.lms_dashboard.refresh();
};

class LMSUserDashboard {
	constructor(page) {
		this.page = page;
		this.active_tab = "users";
		this.data = null;
		this.inject_style();
		this.make_filters();
		this.page.set_primary_action(__("Refresh"), () => this.refresh(), "refresh");
		this.page.add_inner_button(__("Open LMS"), () => window.open("/lms", "_blank"));
		this.page.add_inner_button(__("Export CSV"), () => this.export_csv());
		this.$body = $(`<div class="lms-dash"></div>`).appendTo(this.page.main);
	}

	make_filters() {
		this.filters = {
			course: this.page.add_field({
				fieldname: "course", label: __("Course"), fieldtype: "Link", options: "LMS Course",
				change: () => this.refresh(),
			}),
			member: this.page.add_field({
				fieldname: "member", label: __("User"), fieldtype: "Link", options: "User",
				change: () => this.refresh(),
			}),
			status: this.page.add_field({
				fieldname: "status", label: __("Status"), fieldtype: "Select",
				options: ["", "Completed", "In Progress", "Not Started"],
				change: () => this.refresh(),
			}),
			from_date: this.page.add_field({
				fieldname: "from_date", label: __("Enrolled From"), fieldtype: "Date",
				change: () => this.refresh(),
			}),
			to_date: this.page.add_field({
				fieldname: "to_date", label: __("Enrolled To"), fieldtype: "Date",
				change: () => this.refresh(),
			}),
		};
	}

	get_filter_values() {
		const out = {};
		Object.entries(this.filters).forEach(([k, f]) => {
			const v = f.get_value();
			if (v) out[k] = v;
		});
		return out;
	}

	refresh() {
		clearTimeout(this._t);
		this._t = setTimeout(() => {
			this.$body.html(`<div class="lms-empty">${__("Loading...")}</div>`);
			frappe.call({
				method: `${LMS_DASH_API}.get_dashboard_data`,
				args: this.get_filter_values(),
				callback: (r) => {
					this.data = r.message || {};
					this.render();
				},
			});
		}, 150);
	}

	render() {
		const d = this.data;
		if (!d.enrollments || !d.enrollments.length) {
			this.$body.html(`<div class="lms-empty">${__("No enrollments match the selected filters.")}</div>`);
			return;
		}
		const s = d.summary;
		this.$body.html(`
			<div class="lms-cards">
				${this.card(__("Enrolled Users"), s.users, `${s.enrollments} ${__("enrollments")} · ${s.courses} ${__("courses")}`)}
				${this.card(__("Courses Completed"), s.completed, `${this.pct(s.completed, s.enrollments)} ${__("of enrollments")}`, "green")}
				${this.card(__("In Progress"), s.in_progress, `${s.not_started} ${__("not started")}`, "orange")}
				${this.card(__("Avg. Progress"), `${s.avg_progress}%`, this.bar(s.avg_progress))}
				${this.card(__("Lessons Completed"), `${s.lessons_done} / ${s.lessons_total}`, this.bar(this.ratio(s.lessons_done, s.lessons_total)))}
				${this.card(__("Videos Watched"), `${s.videos_watched} / ${s.videos_total}`, `${this.duration(s.watch_seconds)} ${__("watch time")}`)}
				${this.card(__("Quizzes"), `${s.quizzes_passed} / ${s.quizzes_total}`, `${s.quizzes_attempted} ${__("attempted")} · ${s.quizzes_passed} ${__("passed")}`)}
				${this.card(__("Assignments"), `${s.assignments_submitted} / ${s.assignments_total}`, `${s.assignments_accepted} ${__("accepted")}`)}
			</div>
			<div class="lms-charts">
				<div class="lms-panel"><div class="lms-panel-title">${__("Enrollment Status")}</div><div class="lms-chart-status"></div></div>
				<div class="lms-panel"><div class="lms-panel-title">${__("Average Progress by Course")}</div><div class="lms-chart-course"></div></div>
			</div>
			<div class="lms-panel">
				<div class="lms-tabs">
					<button data-tab="users">${__("By User")} <span>${d.users.length}</span></button>
					<button data-tab="courses">${__("By Course")} <span>${d.courses.length}</span></button>
					<button data-tab="enrollments">${__("All Enrollments")} <span>${d.enrollments.length}</span></button>
					<input type="search" class="form-control input-xs lms-search" placeholder="${__("Search...")}">
				</div>
				<div class="lms-table-wrap"></div>
			</div>
		`);
		this.render_charts();
		this.$body.find(".lms-tabs button").on("click", (e) => {
			this.active_tab = $(e.currentTarget).data("tab");
			this.render_table();
		});
		this.$body.find(".lms-search").on("input", () => this.apply_search());
		this.render_table();
	}

	render_charts() {
		const s = this.data.summary;
		new frappe.Chart(this.$body.find(".lms-chart-status")[0], {
			type: "donut",
			height: 220,
			data: {
				labels: [__("Completed"), __("In Progress"), __("Not Started")],
				datasets: [{ values: [s.completed, s.in_progress, s.not_started] }],
			},
			colors: ["#29CD42", "#FFA00A", "#98A1A9"],
		});
		const courses = this.data.courses.slice(0, 12);
		new frappe.Chart(this.$body.find(".lms-chart-course")[0], {
			type: "bar",
			height: 220,
			data: {
				labels: courses.map((c) => (c.label || c.key).slice(0, 22)),
				datasets: [{ name: __("Avg. Progress %"), values: courses.map((c) => c.avg_progress) }],
			},
			colors: ["#2490EF"],
			axisOptions: { xIsSeries: 0 },
			barOptions: { spaceRatio: 0.5 },
			tooltipOptions: { formatTooltipY: (v) => `${v}%` },
		});
	}

	render_table() {
		const d = this.data;
		this.$body.find(".lms-tabs button").removeClass("active").filter(`[data-tab="${this.active_tab}"]`).addClass("active");
		let html;
		if (this.active_tab === "users") {
			html = this.table(
				[__("User"), __("Enrolled"), __("Completed"), __("Avg. Progress"), __("Lessons"), __("Videos"), __("Watch Time"), __("Quizzes Passed"), __("Assignments"), __("Last Active")],
				d.users.map((u) => `
					<tr class="lms-clickable" data-member="${this.esc(u.key)}">
						<td>${this.user_cell(u.key, u.label, u.user_image)}</td>
						<td>${u.enrolled}</td>
						<td>${u.completed}</td>
						<td>${this.progress_cell(u.avg_progress)}</td>
						<td>${this.frac(u.lessons_done, u.lessons_total)}</td>
						<td>${this.frac(u.videos_watched, u.videos_total)}</td>
						<td>${this.duration(u.watch_seconds)}</td>
						<td>${this.frac(u.quizzes_passed, u.quizzes_total, u.quizzes_attempted)}</td>
						<td>${this.frac(u.assignments_submitted, u.assignments_total)}</td>
						<td class="text-muted">${u.last_active ? frappe.datetime.comment_when(u.last_active) : "-"}</td>
					</tr>`)
			);
		} else if (this.active_tab === "courses") {
			html = this.table(
				[__("Course"), __("Content"), __("Enrolled"), __("Completed"), __("In Progress"), __("Not Started"), __("Avg. Progress"), __("Videos Watched"), __("Watch Time"), __("Quizzes Passed"), __("Assignments")],
				d.courses.map((c) => `
					<tr class="lms-clickable" data-course="${this.esc(c.key)}">
						<td><a href="/lms/courses/${encodeURIComponent(c.key)}" target="_blank" onclick="event.stopPropagation()">${this.esc(c.label || c.key)}</a></td>
						<td class="text-muted small">${c.course_lessons} ${__("lessons")} · ${c.course_videos} ${__("videos")} · ${c.course_quizzes} ${__("quizzes")} · ${c.course_assignments} ${__("assignments")}</td>
						<td>${c.enrolled}</td>
						<td>${c.completed}</td>
						<td>${c.in_progress}</td>
						<td>${c.not_started}</td>
						<td>${this.progress_cell(c.avg_progress)}</td>
						<td>${this.frac(c.videos_watched, c.videos_total)}</td>
						<td>${this.duration(c.watch_seconds)}</td>
						<td>${this.frac(c.quizzes_passed, c.quizzes_total, c.quizzes_attempted)}</td>
						<td>${this.frac(c.assignments_submitted, c.assignments_total)}</td>
					</tr>`)
			);
		} else {
			html = this.table(
				[__("User"), __("Course"), __("Status"), __("Progress"), __("Lessons"), __("Videos"), __("Watch Time"), __("Quizzes Passed"), __("Assignments"), __("Enrolled On")],
				d.enrollments.map((e) => `
					<tr class="lms-clickable" data-member="${this.esc(e.member)}" data-member-course="${this.esc(e.course)}">
						<td>${this.user_cell(e.member, e.member_name)}</td>
						<td>${this.esc(e.course_title)}</td>
						<td>${this.status_pill(e.status)}</td>
						<td>${this.progress_cell(e.progress)}</td>
						<td>${this.frac(e.lessons_done, e.lessons_total)}</td>
						<td>${this.frac(e.videos_watched, e.videos_total)}</td>
						<td>${this.duration(e.watch_seconds)}</td>
						<td>${this.frac(e.quizzes_passed, e.quizzes_total, e.quizzes_attempted)}</td>
						<td>${this.frac(e.assignments_submitted, e.assignments_total)}</td>
						<td class="text-muted">${frappe.datetime.str_to_user(e.enrolled_on).split(" ")[0]}</td>
					</tr>`)
			);
		}
		const $wrap = this.$body.find(".lms-table-wrap").html(html);
		$wrap.find("tr[data-member]").on("click", (e) => {
			const $tr = $(e.currentTarget);
			this.show_user_detail($tr.data("member"), $tr.data("member-course"));
		});
		$wrap.find("tr[data-course]").on("click", (e) => {
			this.filters.course.set_value($(e.currentTarget).data("course"));
			this.active_tab = "enrollments";
		});
		this.apply_search();
	}

	apply_search() {
		const q = (this.$body.find(".lms-search").val() || "").toLowerCase();
		this.$body.find(".lms-table-wrap tbody tr").each(function () {
			$(this).toggle(!q || $(this).text().toLowerCase().includes(q));
		});
	}

	show_user_detail(member, course) {
		frappe.call({
			method: `${LMS_DASH_API}.get_user_detail`,
			args: { member, course: course || this.filters.course.get_value() || null },
			callback: (r) => {
				const d = r.message;
				const dialog = new frappe.ui.Dialog({ title: d.user.full_name || member, size: "extra-large" });
				const courses_html = d.courses.map((c) => `
					<div class="lms-detail-course">
						<div class="lms-detail-head">
							<div>
								<a href="/lms/courses/${encodeURIComponent(c.course)}" target="_blank"><b>${this.esc(c.course_title)}</b></a>
								${this.status_pill(c.status)}
								<div class="text-muted small">${__("Enrolled on")} ${frappe.datetime.str_to_user(c.enrolled_on).split(" ")[0]}</div>
							</div>
							<div style="min-width:180px">${this.progress_cell(c.progress)}</div>
						</div>
						<div class="lms-detail-stats">
							<span>${__("Lessons")}: <b>${c.lessons_done}/${c.lessons_total}</b></span>
							<span>${__("Videos")}: <b>${c.videos_watched}/${c.videos_total}</b> (${this.duration(c.watch_seconds)})</span>
							<span>${__("Quizzes")}: <b>${c.quizzes_passed}/${c.quizzes_total}</b> ${__("passed")}</span>
							<span>${__("Assignments")}: <b>${c.assignments_submitted}/${c.assignments_total}</b> ${__("submitted")}</span>
						</div>
						${c.lessons.length ? this.table(
							["#", __("Lesson"), __("Completed"), __("Video Watch Time"), __("Quiz"), __("Assignment")],
							c.lessons.map((l, i) => `
								<tr>
									<td class="text-muted">${i + 1}</td>
									<td>${this.esc(l.title)}</td>
									<td>${l.completed ? `<span class="indicator-pill green">${__("Yes")}</span>` : `<span class="indicator-pill gray">${__("No")}</span>`}</td>
									<td>${l.videos ? (l.watch_seconds ? this.duration(l.watch_seconds) : `<span class="text-muted">${__("Not watched")}</span>`) : "-"}</td>
									<td>${l.quizzes.length ? l.quizzes.map((q) => q.attempts
										? `<span class="indicator-pill ${q.passed ? "green" : "red"}">${this.esc(q.quiz)}: ${q.best}% · ${q.attempts} ${__("attempt(s)")}</span>`
										: `<span class="indicator-pill gray">${this.esc(q.quiz)}: ${__("Not attempted")}</span>`).join(" ") : "-"}</td>
									<td>${l.assignments.length ? l.assignments.map((a) =>
										`<span class="indicator-pill ${{ Pass: "green", Fail: "red", "Not Graded": "orange" }[a.status] || "gray"}">${this.esc(a.assignment)}: ${__(a.status)}</span>`).join(" ") : "-"}</td>
								</tr>`)
						) : `<div class="text-muted small">${__("This course has no lessons yet.")}</div>`}
					</div>`).join("");
				dialog.$body.html(`<div class="lms-dash">${courses_html || __("No enrollments")}</div>`);
				dialog.show();
			},
		});
	}

	export_csv() {
		if (!this.data || !this.data.enrollments) return;
		const rows = [["User", "Name", "Course", "Status", "Progress %", "Lessons Done", "Lessons Total", "Videos Watched", "Videos Total", "Watch Time (min)", "Quizzes Attempted", "Quizzes Passed", "Quizzes Total", "Assignments Submitted", "Assignments Accepted", "Assignments Total", "Enrolled On"]];
		this.data.enrollments.forEach((e) => rows.push([e.member, e.member_name, e.course_title, e.status, e.progress, e.lessons_done, e.lessons_total, e.videos_watched, e.videos_total, Math.round(e.watch_seconds / 60), e.quizzes_attempted, e.quizzes_passed, e.quizzes_total, e.assignments_submitted, e.assignments_accepted, e.assignments_total, e.enrolled_on]));
		frappe.tools.downloadify(rows, null, "lms_user_progress");
	}

	// ---- helpers ----
	esc(v) { return frappe.utils.escape_html(v == null ? "" : String(v)); }
	ratio(a, b) { return b ? Math.round((a / b) * 100) : 0; }
	pct(a, b) { return `${this.ratio(a, b)}%`; }
	card(label, value, sub, color) {
		return `<div class="lms-card ${color || ""}"><div class="lms-card-label">${label}</div><div class="lms-card-value">${value}</div><div class="lms-card-sub">${sub || ""}</div></div>`;
	}
	bar(p) { return `<div class="lms-bar"><div style="width:${Math.min(p, 100)}%"></div></div>`; }
	progress_cell(p) { return `<div class="lms-progress">${this.bar(p)}<span>${p}%</span></div>`; }
	frac(a, b, attempted) {
		if (!b) return `<span class="text-muted">-</span>`;
		const title = attempted != null ? ` title="${attempted} ${__("attempted")}"` : "";
		return `<span${title}>${a} / ${b}</span>`;
	}
	duration(sec) {
		sec = Math.round(sec || 0);
		if (!sec) return `<span class="text-muted">0m</span>`;
		const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
		return h ? `${h}h ${m}m` : m ? `${m}m ${s}s` : `${s}s`;
	}
	status_pill(s) {
		const c = { Completed: "green", "In Progress": "orange", "Not Started": "gray" }[s] || "gray";
		return `<span class="indicator-pill ${c}">${__(s)}</span>`;
	}
	user_cell(email, name, image) {
		return `<div class="lms-user">${frappe.avatar(email, "avatar-small", name, image)}<div><div>${this.esc(name || email)}</div><div class="text-muted small">${this.esc(email)}</div></div></div>`;
	}
	table(headers, rows) {
		return `<table class="table lms-table"><thead><tr>${headers.map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.join("")}</tbody></table>`;
	}

	inject_style() {
		if (document.getElementById("lms-dash-style")) return;
		$(`<style id="lms-dash-style">
			.lms-dash { padding: 4px 0 24px; }
			.lms-empty { padding: 60px; text-align: center; color: var(--text-muted); }
			.lms-cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: 12px; margin-bottom: 16px; }
			.lms-card { background: var(--card-bg); border: 1px solid var(--border-color); border-radius: var(--border-radius-md); padding: 14px 16px; border-left: 3px solid var(--blue-500); }
			.lms-card.green { border-left-color: var(--green-500); }
			.lms-card.orange { border-left-color: var(--orange-500); }
			.lms-card-label { color: var(--text-muted); font-size: var(--text-sm); }
			.lms-card-value { font-size: 24px; font-weight: 600; color: var(--heading-color); margin: 4px 0; }
			.lms-card-sub { color: var(--text-muted); font-size: var(--text-xs); }
			.lms-bar { height: 6px; background: var(--gray-200); border-radius: 3px; overflow: hidden; flex: 1; min-width: 60px; margin-top: 6px; }
			.lms-bar > div { height: 100%; background: var(--green-500); border-radius: 3px; }
			.lms-progress { display: flex; align-items: center; gap: 8px; }
			.lms-progress .lms-bar { margin-top: 0; }
			.lms-progress span { font-size: var(--text-sm); min-width: 42px; text-align: right; }
			.lms-charts { display: grid; grid-template-columns: 1fr 2fr; gap: 12px; margin-bottom: 16px; }
			@media (max-width: 900px) { .lms-charts { grid-template-columns: 1fr; } }
			.lms-panel { background: var(--card-bg); border: 1px solid var(--border-color); border-radius: var(--border-radius-md); padding: 12px 16px; }
			.lms-panel-title { font-weight: 600; color: var(--heading-color); margin-bottom: 4px; }
			.lms-tabs { display: flex; gap: 6px; align-items: center; border-bottom: 1px solid var(--border-color); padding-bottom: 10px; margin-bottom: 4px; flex-wrap: wrap; }
			.lms-tabs button { border: none; background: transparent; padding: 6px 12px; border-radius: var(--border-radius); color: var(--text-muted); font-weight: 500; }
			.lms-tabs button.active { background: var(--control-bg); color: var(--text-color); }
			.lms-tabs button span { font-size: var(--text-xs); background: var(--gray-200); border-radius: 8px; padding: 0 6px; margin-left: 4px; }
			.lms-search { max-width: 220px; margin-left: auto; }
			.lms-table-wrap { overflow-x: auto; }
			.lms-table { margin: 0; font-size: var(--text-sm); }
			.lms-table th { color: var(--text-muted); font-weight: 500; white-space: nowrap; border-top: none !important; }
			.lms-table td { vertical-align: middle !important; white-space: nowrap; }
			.lms-clickable { cursor: pointer; }
			.lms-clickable:hover { background: var(--fg-hover-color); }
			.lms-user { display: flex; align-items: center; gap: 8px; }
			.lms-detail-course { border: 1px solid var(--border-color); border-radius: var(--border-radius-md); padding: 12px 16px; margin-bottom: 14px; }
			.lms-detail-head { display: flex; justify-content: space-between; align-items: center; gap: 16px; }
			.lms-detail-head .indicator-pill { margin-left: 8px; }
			.lms-detail-stats { display: flex; gap: 20px; flex-wrap: wrap; margin: 10px 0; font-size: var(--text-sm); color: var(--text-muted); }
		</style>`).appendTo("head");
	}
}
