import json
import re
from collections import defaultdict

import frappe
from frappe.utils import flt, getdate

ALLOWED_ROLES = ["System Manager", "Moderator", "Course Creator", "Batch Evaluator"]
VIDEO_EXT = (".mp4", ".webm", ".mov", ".m4v", ".ogg", ".ogv", ".mkv")

MACRO_PATTERNS = {
	"video": re.compile(r"{{\s*(?:YouTubeVideo|Video)\(\s*['\"](.+?)['\"]\s*\)\s*}}"),
	"quiz": re.compile(r"{{\s*Quiz\(\s*['\"](.+?)['\"]\s*\)\s*}}"),
	"assignment": re.compile(r"{{\s*Assignment\(\s*['\"](.+?)['\"]\s*\)\s*}}"),
}


def _check_access():
	frappe.only_for(ALLOWED_ROLES)


def _parse_lesson(lesson):
	"""Return the videos, quizzes and assignments embedded in a lesson."""
	videos, quizzes, assignments = [], [], []

	try:
		blocks = json.loads(lesson.content or "{}").get("blocks", [])
	except (ValueError, AttributeError):
		blocks = []

	for block in blocks:
		btype, data = block.get("type"), block.get("data") or {}
		if btype == "embed" and data.get("source"):
			videos.append(data["source"])
		elif btype == "upload":
			url = (data.get("file_url") or "").lower()
			if (data.get("file_type") or "").lower() in ("video", "mp4", "webm", "mov") or url.endswith(VIDEO_EXT):
				videos.append(data.get("file_url"))
		elif btype == "quiz" and data.get("quiz"):
			quizzes.append(data["quiz"])
		elif btype == "assignment" and data.get("assignment"):
			assignments.append(data["assignment"])

	# Older lessons store content in fields / Jinja-style macros
	if lesson.youtube:
		videos.append(lesson.youtube)
	if lesson.quiz_id:
		quizzes.append(lesson.quiz_id)
	body = lesson.body or ""
	videos += MACRO_PATTERNS["video"].findall(body)
	quizzes += MACRO_PATTERNS["quiz"].findall(body)
	for value in MACRO_PATTERNS["assignment"].findall(body):
		assignments.append(value.split("-")[0] if value.rsplit("-", 1)[-1] in ("PDF", "URL", "Document", "Image", "Text") else value)

	unique = lambda items: list(dict.fromkeys(i for i in items if i))
	return unique(videos), unique(quizzes), unique(assignments)


def _load(course=None, member=None, from_date=None, to_date=None):
	enrollment_filters = {}
	if course:
		enrollment_filters["course"] = course
	if member:
		enrollment_filters["member"] = member
	if from_date and to_date:
		enrollment_filters["creation"] = ["between", [getdate(from_date), f"{getdate(to_date)} 23:59:59"]]
	elif from_date:
		enrollment_filters["creation"] = [">=", getdate(from_date)]
	elif to_date:
		enrollment_filters["creation"] = ["<=", f"{getdate(to_date)} 23:59:59"]

	enrollments = frappe.get_all(
		"LMS Enrollment",
		filters=enrollment_filters,
		fields=["member", "member_name", "course", "progress", "creation", "modified"],
		order_by="creation desc",
	)
	if not enrollments:
		return None

	members = list({e.member for e in enrollments})
	courses = list({e.course for e in enrollments})

	course_titles = dict(frappe.get_all("LMS Course", filters={"name": ["in", courses]}, fields=["name", "title"], as_list=True))
	user_info = {
		u.name: u
		for u in frappe.get_all("User", filters={"name": ["in", members]}, fields=["name", "full_name", "user_image", "last_active"])
	}

	lessons = frappe.get_all(
		"Course Lesson",
		filters={"course": ["in", courses]},
		fields=["name", "title", "course", "chapter", "content", "body", "youtube", "quiz_id"],
	)
	chapter_order = {
		(r.parent, r.chapter): r.idx
		for r in frappe.get_all("Chapter Reference", filters={"parent": ["in", courses]}, fields=["parent", "chapter", "idx"])
	}
	lesson_order = {
		(r.parent, r.lesson): r.idx
		for r in frappe.get_all("Lesson Reference", filters={"parenttype": "Course Chapter"}, fields=["parent", "lesson", "idx"])
	}

	course_lessons = defaultdict(list)
	for lesson in lessons:
		lesson.videos, lesson.quizzes, lesson.assignments = _parse_lesson(lesson)
		lesson.sort_key = (chapter_order.get((lesson.course, lesson.chapter), 999), lesson_order.get((lesson.chapter, lesson.name), 999))
		del lesson["content"], lesson["body"]
		course_lessons[lesson.course].append(lesson)
	for items in course_lessons.values():
		items.sort(key=lambda l: l.sort_key)

	completed = {
		(r.member, r.lesson)
		for r in frappe.get_all(
			"LMS Course Progress",
			filters={"member": ["in", members], "course": ["in", courses], "status": "Complete"},
			fields=["member", "lesson"],
		)
	}

	watch = defaultdict(float)  # (member, lesson) -> seconds
	watched_sources = set()  # (member, lesson, source)
	for r in frappe.get_all(
		"LMS Video Watch Duration",
		filters={"member": ["in", members], "course": ["in", courses]},
		fields=["member", "lesson", "source", "watch_time"],
	):
		watch[(r.member, r.lesson)] += flt(r.watch_time)
		watched_sources.add((r.member, r.lesson, r.source))

	quiz_results = {}  # (member, quiz) -> dict
	for r in frappe.get_all(
		"LMS Quiz Submission",
		filters={"member": ["in", members]},
		fields=["member", "quiz", "percentage", "passing_percentage"],
	):
		key = (r.member, r.quiz)
		res = quiz_results.setdefault(key, {"attempts": 0, "best": 0.0, "passed": False})
		res["attempts"] += 1
		res["best"] = max(res["best"], flt(r.percentage))
		if flt(r.percentage) >= flt(r.passing_percentage):
			res["passed"] = True

	assignment_status = {}  # (member, assignment) -> status
	for r in frappe.get_all(
		"LMS Assignment Submission",
		filters={"member": ["in", members]},
		fields=["member", "assignment", "status"],
		order_by="creation asc",
	):
		assignment_status[(r.member, r.assignment)] = r.status or "Not Graded"

	return frappe._dict(
		enrollments=enrollments,
		course_titles=course_titles,
		user_info=user_info,
		course_lessons=course_lessons,
		completed=completed,
		watch=watch,
		watched_sources=watched_sources,
		quiz_results=quiz_results,
		assignment_status=assignment_status,
	)


def _enrollment_stats(d, enrollment):
	member, course = enrollment.member, enrollment.course
	lessons = d.course_lessons.get(course, [])
	s = frappe._dict(
		member=member,
		member_name=enrollment.member_name or (d.user_info.get(member) or {}).get("full_name") or member,
		course=course,
		course_title=d.course_titles.get(course, course),
		progress=round(flt(enrollment.progress), 1),
		enrolled_on=enrollment.creation,
		lessons_total=len(lessons),
		lessons_done=0,
		videos_total=0,
		videos_watched=0,
		watch_seconds=0.0,
		quizzes_total=0,
		quizzes_attempted=0,
		quizzes_passed=0,
		assignments_total=0,
		assignments_submitted=0,
		assignments_accepted=0,
	)
	for lesson in lessons:
		if (member, lesson.name) in d.completed:
			s.lessons_done += 1
		s.videos_total += len(lesson.videos)
		lesson_watch = d.watch.get((member, lesson.name), 0)
		s.watch_seconds += lesson_watch
		if lesson.videos:
			watched = sum(1 for v in lesson.videos if (member, lesson.name, v) in d.watched_sources)
			# watch rows can store a slightly different URL; fall back to "any watch time on this lesson"
			if not watched and lesson_watch:
				watched = 1
			s.videos_watched += min(watched, len(lesson.videos))
		for quiz in lesson.quizzes:
			s.quizzes_total += 1
			res = d.quiz_results.get((member, quiz))
			if res:
				s.quizzes_attempted += 1
				s.quizzes_passed += 1 if res["passed"] else 0
		for assignment in lesson.assignments:
			s.assignments_total += 1
			status = d.assignment_status.get((member, assignment))
			if status:
				s.assignments_submitted += 1
				s.assignments_accepted += 1 if status == "Pass" else 0

	has_activity = s.progress > 0 or s.lessons_done or s.watch_seconds or s.quizzes_attempted or s.assignments_submitted
	s.status = "Completed" if s.progress >= 100 else ("In Progress" if has_activity else "Not Started")
	s.watch_seconds = round(s.watch_seconds)
	return s


@frappe.whitelist()
def get_filter_options():
	_check_access()
	return {
		"courses": frappe.get_all("LMS Course", fields=["name", "title"], order_by="title asc"),
		"members": frappe.db.sql(
			"""select distinct e.member as name, coalesce(u.full_name, e.member_name, e.member) as full_name
			from `tabLMS Enrollment` e left join `tabUser` u on u.name = e.member
			order by full_name""",
			as_dict=True,
		),
	}


@frappe.whitelist()
def get_dashboard_data(course=None, member=None, from_date=None, to_date=None, status=None):
	_check_access()
	d = _load(course, member, from_date, to_date)
	empty = {"summary": {}, "enrollments": [], "users": [], "courses": []}
	if not d:
		return empty

	rows = [_enrollment_stats(d, e) for e in d.enrollments]
	if status:
		rows = [r for r in rows if r.status == status]
	if not rows:
		return empty

	sum_keys = [
		"lessons_total", "lessons_done", "videos_total", "videos_watched", "watch_seconds",
		"quizzes_total", "quizzes_attempted", "quizzes_passed",
		"assignments_total", "assignments_submitted", "assignments_accepted",
	]

	def aggregate(group_key, label_key):
		groups = {}
		for r in rows:
			g = groups.setdefault(r[group_key], frappe._dict({k: 0 for k in sum_keys}, key=r[group_key], label=r[label_key],
				enrolled=0, completed=0, in_progress=0, not_started=0, progress_sum=0.0))
			g.enrolled += 1
			g.progress_sum += r.progress
			g[{"Completed": "completed", "In Progress": "in_progress", "Not Started": "not_started"}[r.status]] += 1
			for k in sum_keys:
				g[k] += r[k]
		out = []
		for g in groups.values():
			g.avg_progress = round(g.pop("progress_sum") / g.enrolled, 1)
			out.append(g)
		return sorted(out, key=lambda g: (-g.avg_progress, g.label or ""))

	users = aggregate("member", "member_name")
	for u in users:
		info = d.user_info.get(u.key) or {}
		u.user_image = info.get("user_image")
		u.last_active = info.get("last_active")

	courses = aggregate("course", "course_title")
	for c in courses:
		lessons = d.course_lessons.get(c.key, [])
		c.course_lessons = len(lessons)
		c.course_videos = sum(len(l.videos) for l in lessons)
		c.course_quizzes = sum(len(l.quizzes) for l in lessons)
		c.course_assignments = sum(len(l.assignments) for l in lessons)

	totals = {k: sum(r[k] for r in rows) for k in sum_keys}
	summary = dict(
		totals,
		users=len(users),
		enrollments=len(rows),
		courses=len(courses),
		completed=sum(1 for r in rows if r.status == "Completed"),
		in_progress=sum(1 for r in rows if r.status == "In Progress"),
		not_started=sum(1 for r in rows if r.status == "Not Started"),
		avg_progress=round(sum(r.progress for r in rows) / len(rows), 1),
	)
	return {"summary": summary, "enrollments": rows, "users": users, "courses": courses}


@frappe.whitelist()
def get_course_lesson_stats(course):
	"""Per-lesson completion, video and quiz stats for one course."""
	_check_access()
	d = _load(course)
	if not d:
		return []
	members = {e.member for e in d.enrollments}
	enrolled = len(members) or 1
	out = []
	for i, lesson in enumerate(d.course_lessons.get(course, []), start=1):
		completed = sum(1 for m in members if (m, lesson.name) in d.completed)
		viewers = [m for m in members if d.watch.get((m, lesson.name))]
		quiz_attempted = quiz_passed = 0
		for q in lesson.quizzes:
			for m in members:
				res = d.quiz_results.get((m, q))
				if res:
					quiz_attempted += 1
					quiz_passed += 1 if res["passed"] else 0
		submitted = sum(1 for a in lesson.assignments for m in members if (m, a) in d.assignment_status)
		out.append({
			"idx": i,
			"name": lesson.name,
			"title": (lesson.title or "").strip(),
			"completed": completed,
			"completion_rate": round(completed * 100 / enrolled, 1),
			"videos": len(lesson.videos),
			"viewers": len(viewers),
			"watch_seconds": round(sum(d.watch.get((m, lesson.name), 0) for m in members)),
			"quizzes": len(lesson.quizzes),
			"quiz_attempted": quiz_attempted,
			"quiz_passed": quiz_passed,
			"assignments": len(lesson.assignments),
			"assignments_submitted": submitted,
		})
	return out


@frappe.whitelist()
def get_user_detail(member, course=None):
	"""Lesson-by-lesson breakdown for one user."""
	_check_access()
	d = _load(course, member)
	if not d:
		return {"user": {"name": member}, "courses": []}

	info = d.user_info.get(member) or {}
	out = []
	for e in d.enrollments:
		stats = _enrollment_stats(d, e)
		lessons = []
		for lesson in d.course_lessons.get(e.course, []):
			lessons.append({
				"name": lesson.name,
				"title": lesson.title,
				"completed": (member, lesson.name) in d.completed,
				"videos": len(lesson.videos),
				"watch_seconds": round(d.watch.get((member, lesson.name), 0)),
				"quizzes": [
					dict(quiz=q, **(d.quiz_results.get((member, q)) or {"attempts": 0, "best": None, "passed": False}))
					for q in lesson.quizzes
				],
				"assignments": [
					{"assignment": a, "status": d.assignment_status.get((member, a)) or "Not Submitted"}
					for a in lesson.assignments
				],
			})
		stats.lessons = lessons
		out.append(stats)

	return {
		"user": {"name": member, "full_name": info.get("full_name") or member, "user_image": info.get("user_image"), "last_active": info.get("last_active")},
		"courses": out,
	}
