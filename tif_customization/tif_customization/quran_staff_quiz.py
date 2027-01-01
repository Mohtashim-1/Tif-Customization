"""Show each Quran Learning staff member the quiz for their own level."""

import json

import frappe
from frappe import _
from frappe.utils import flt

COURSE = "quran-learning-2"
LESSON_TITLE = "اسٹاف کوئز - مطالعہ قرآن حصہ اول"
LEVELS = ("Beginner", "Intermediate", "Advance")
QUIZ_BY_LEVEL = {
	"Beginner": "quran-book-1-beginner",
	"Intermediate": "quran-book-1-intermediate",
	"Advance": "quran-book-1-advance",
}
LEVEL_LABEL = {
	"Beginner": "1-Beginner",
	"Intermediate": "2-Intermediate",
	"Advance": "3-Advance",
}
STAFF_QUIZZES = set(QUIZ_BY_LEVEL.values())
PENDING_TEXT = {
	"Beginner": "آپ کا کوئز 1-Beginner سطح کا ہے۔ اس سطح کا پرچہ ابھی شامل نہیں کیا گیا۔",
	"Intermediate": "آپ کا کوئز 2-Intermediate سطح کا ہے۔ اس سطح کا پرچہ ابھی شامل نہیں کیا گیا۔",
}


def staff_quiz_lesson():
	return frappe.db.get_value(
		"Course Lesson",
		{"course": COURSE, "title": LESSON_TITLE},
		"name",
	)


def can_review_staff_quiz(user=None):
	user = user or frappe.session.user
	if not user or user == "Guest":
		return False
	if user == "Administrator":
		return True
	roles = set(frappe.get_roles(user))
	if roles & {"System Manager", "Moderator", "Course Creator"}:
		return True
	instructors = frappe.get_all(
		"Course Instructor",
		filters={"parent": COURSE, "parenttype": "LMS Course"},
		pluck="instructor",
	)
	return user in instructors


def employee_for_user(user=None):
	user = user or frappe.session.user
	if not user or user == "Guest":
		return None
	employee = frappe.db.get_value(
		"Employee",
		{"user_id": user, "status": "Active"},
		["name", "custom_quran_quiz_level"],
		as_dict=True,
	)
	if employee:
		return employee
	return frappe.db.get_value(
		"Employee",
		{"company_email": user, "status": "Active"},
		["name", "custom_quran_quiz_level"],
		as_dict=True,
	)


def quiz_level_for_user(user=None):
	employee = employee_for_user(user)
	level = (employee or {}).get("custom_quran_quiz_level")
	return level if level in LEVELS else None


def quiz_for_user(user=None):
	level = quiz_level_for_user(user)
	quiz = QUIZ_BY_LEVEL.get(level)
	if quiz and frappe.db.exists("LMS Quiz", quiz):
		return quiz
	return None


def _deny_wrong_quiz(quiz):
	if quiz not in STAFF_QUIZZES or can_review_staff_quiz():
		return
	if quiz_for_user() != quiz:
		frappe.throw(_("This quiz is not assigned to your Quran study level."), frappe.PermissionError)


def _replace_quiz_block(content, user):
	try:
		payload = json.loads(content or "{}")
	except (TypeError, ValueError):
		return content

	blocks = payload.get("blocks") or []
	changed = False
	level = quiz_level_for_user(user)
	assigned = quiz_for_user(user)
	reviewer = can_review_staff_quiz(user)

	for block in blocks:
		if block.get("type") != "quiz":
			continue
		quiz = (block.get("data") or {}).get("quiz")
		if quiz not in STAFF_QUIZZES:
			continue
		changed = True
		if reviewer and not assigned:
			block["data"]["quiz"] = QUIZ_BY_LEVEL["Advance"]
			continue
		if assigned:
			block["data"]["quiz"] = assigned
			continue
		message = PENDING_TEXT.get(level) or "آپ کی قرآن کوئز کی سطح اسٹاف ریکارڈ میں درج نہیں ہے۔"
		block["type"] = "paragraph"
		block["data"] = {"text": message}

	if not changed:
		return content
	return json.dumps(payload, ensure_ascii=False)


@frappe.whitelist(allow_guest=True)
def get_lesson(course, chapter, lesson):
	from lms.lms.utils import get_lesson as lms_get_lesson

	details = lms_get_lesson(course, chapter, lesson)
	if not details or course != COURSE or details.get("title") != LESSON_TITLE:
		return details
	if details.get("content"):
		details["content"] = _replace_quiz_block(details["content"], frappe.session.user)
	return details


@frappe.whitelist()
def quiz_summary(quiz, results):
	from lms.lms.doctype.lms_quiz.lms_quiz import quiz_summary as lms_quiz_summary

	_deny_wrong_quiz(quiz)
	return lms_quiz_summary(quiz, results)


@frappe.whitelist()
def check_answer(question, type, answers):
	from lms.lms.doctype.lms_quiz.lms_quiz import check_answer as lms_check_answer

	quiz = frappe.db.get_value("LMS Quiz Question", {"question": question}, "parent")
	_deny_wrong_quiz(quiz)
	return lms_check_answer(question, type, answers)


def quiz_has_permission(doc, ptype=None, user=None):
	"""Controllers can deny access. They cannot grant it."""
	if doc.name not in STAFF_QUIZZES:
		return True
	user = user or frappe.session.user
	if can_review_staff_quiz(user):
		return True
	if ptype and ptype not in ("read", "select"):
		return False
	return quiz_for_user(user) == doc.name


def mark_staff_quiz_progress(doc, method=None):
	if doc.quiz not in STAFF_QUIZZES:
		return
	if flt(doc.percentage) < flt(doc.passing_percentage):
		return

	lesson = staff_quiz_lesson()
	if not lesson:
		return

	member = doc.member or doc.owner
	enrollment = frappe.db.exists("LMS Enrollment", {"course": COURSE, "member": member})
	if not enrollment:
		return

	if not frappe.db.exists(
		"LMS Course Progress",
		{"lesson": lesson, "member": member, "status": "Complete"},
	):
		frappe.get_doc(
			{
				"doctype": "LMS Course Progress",
				"lesson": lesson,
				"status": "Complete",
				"member": member,
			}
		).save(ignore_permissions=True)

	from lms.lms.utils import get_course_progress

	frappe.db.set_value(
		"LMS Enrollment",
		enrollment,
		"progress",
		get_course_progress(COURSE, member),
	)
