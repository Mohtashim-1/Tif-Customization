# Copyright (c) 2026, mohtashim and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.naming import make_autoname
from frappe.utils import getdate, nowdate, random_string

from tif_customization.tif_customization.api.training_feedback_portal import build_feedback_link
from tif_customization.tif_customization.field_visit_enrolment_access import (
	validate_farhan_only_field_visit,
)
from tif_customization.tif_customization.model_school import sync_model_school_field
from tif_customization.tif_customization.field_visit_supervisor_only import (
	validate_supervisor_only_field_visit,
)
from tif_customization.tif_customization.field_visit_travel_cost import sync_travel_cost

STANDARD_VISIT_NAME = re.compile(r"^FV-\d{2}-\d{2}-\d+$")
LEGACY_ME_YES_NO_FIELDS = (
	"me_teachers_training_session",
	"me_used_teachers_guide",
	"me_took_assessment",
)
LEGACY_ME_COUNT_FIELDS = ("me_number_of_teachers_mqh", "me_classes_per_week")


def get_legacy_me_answer_updates(visit):
	updates = {}
	for fieldname in LEGACY_ME_YES_NO_FIELDS:
		value = str(visit.get(fieldname)).strip()
		if value == "1":
			updates[fieldname] = "Yes"
		elif value == "0":
			updates[fieldname] = "No" if visit.get("type") == "M&E" else ""
	for fieldname in LEGACY_ME_COUNT_FIELDS:
		if str(visit.get(fieldname)).strip() == "0":
			updates[fieldname] = ""
	return updates


class FieldVisit(Document):
	def set_new_name(self, force=False, set_name=None, set_child_names=True):
		# Mobile / import sometimes sends school or person name as the ID.
		if self.name and not STANDARD_VISIT_NAME.match(str(self.name).strip()):
			self.name = None
			self.flags.name_set = False
			force = True
		super().set_new_name(force=force, set_name=set_name, set_child_names=set_child_names)

	def autoname(self):
		"""FV-MM-YY-##### using the visit date so the document no matches the visit month."""
		d = getdate(self.get_visit_date() or nowdate())
		self.naming_series = "FV-.MM.-.YY.-"
		self.name = make_autoname(f"FV-{d.strftime('%m')}-{d.strftime('%y')}-.#####")

	def get_visit_date(self):
		t = (self.type or "").strip()
		if t in ("Marketing", "Visits", "Registration of New Schools"):
			return self.visit_date or (getdate(self.timestamp) if self.timestamp else None)
		if t == "M&E":
			return self.me_visit_date or self.me_starting_date or (
				getdate(self.me_timestamp) if self.me_timestamp else None
			)
		if t == "Training" or t in ("Workshop", "Teachers Training Meeting", "Workshop Conducted", "Workshop Arranged"):
			return self.training_date or (
				getdate(self.training_timestamp) if self.training_timestamp else None
			)
		if t in ("Meeting", "Meeting with Ulama and Educationist", "Internal Meeting"):
			return self.mt_meeting_date or (getdate(self.mt_timestamp) if self.mt_timestamp else None)
		if t in (
			"Academic / Other Official Tasks",
			"Academic",
			"Academic Task",
			"Other Official Tasks",
			"Headoffice/ Regional Office/ Out of Station Visit",
			"Other",
			"Co-curricular Activity",
			"Quiz Arranged",
		):
			return self.ot_date or self.visit_date
		if t == "Joint Visit with SME":
			return self.me_visit_date or self.visit_date
		if t in (
			"Enrolment of Participants",
			"Enrolment of Participant in ELP/ TECC/ TTC/ Online Tajweed",
			"Attendance / Registration in One Day / Half day Workshop",
			"Registration of Participant in Workshops",
		):
			return self.training_date or self.visit_date
		return (
			self.visit_date
			or self.me_visit_date
			or self.training_date
			or self.mt_meeting_date
			or self.ot_date
		)

	def before_validate(self):
		self.update(get_legacy_me_answer_updates(self))
		# Mobile / older clients may send lowercase "participants"
		if (self.type or "").strip() == "Enrolment of participants":
			self.type = "Enrolment of Participants"

	def before_update_after_submit(self):
		self.update(get_legacy_me_answer_updates(self))

	def _validate_selects(self):
		previous = self.get_doc_before_save()
		if not previous:
			return super()._validate_selects()

		# Existing visits may contain retired options with no unambiguous replacement.
		# Keep those answers when unchanged and validate all new choices normally.
		legacy = {}
		for df in self.meta.get_select_fields():
			value = self.get(df.fieldname)
			if not value or not df.options or value != previous.get(df.fieldname):
				continue
			if str(value).strip() not in df.options.split("\n"):
				legacy[df.fieldname] = value
				self.set(df.fieldname, None)
		try:
			super()._validate_selects()
		finally:
			self.update(legacy)

	def validate(self):
		self._block_field_officer_edit_on_submit()
		sync_model_school_field(self)
		sync_travel_cost(self)
		self._sync_pending_school_name()
		self._clear_date_typed_as_officer()
		validate_supervisor_only_field_visit(self)
		validate_farhan_only_field_visit(self)
		self._block_duplicate_school_same_day()
		if self.type in ("Training", "Workshop", "Teachers Training Meeting"):
			self._validate_training_attendees()
			self._sync_training_attendee_defaults()
		self._validate_volunteer_enrolments()
		self._validate_ambassador_enrolments()
		self._validate_enrolment_participants()
		self._validate_workshop_attendees()
		self._sync_school_contacts()

	def _block_duplicate_school_same_day(self):
		"""Field staff: one visit per school per calendar day (portal + desk)."""
		from tif_customization.tif_customization.field_visit_approval import (
			assert_no_duplicate_school_same_day,
		)

		school = (
			(self.school_name or "").strip()
			or (getattr(self, "me_school_name", None) or "").strip()
			or (getattr(self, "pending_school_name", None) or "").strip()
		)
		assert_no_duplicate_school_same_day(
			doc_type=self.type,
			activity_date=self.get_visit_date() if hasattr(self, "get_visit_date") else self.visit_date,
			school_name=school,
			visit_by=self.visit_by,
			owner=self.owner or frappe.session.user,
			exclude_name=None if self.is_new() else self.name,
		)

	def _block_field_officer_edit_on_submit(self):
		"""Field Officers may create/submit, but cannot change already-submitted visits.

		During submit(), in-memory docstatus becomes 1 before validate runs — allow that
		transition when the DB row is still Draft (0).
		"""
		from frappe.utils import cint

		from tif_customization.tif_customization.field_visit_permissions import (
			can_edit_submitted_field_visit,
		)

		if self.is_new() or cint(self.docstatus) != 1:
			return
		if can_edit_submitted_field_visit():
			return
		# Draft → Submit is allowed for Field Officers.
		db_status = cint(frappe.db.get_value(self.doctype, self.name, "docstatus") or 0)
		if db_status == 0:
			return
		frappe.throw(
			_(
				"Submitted Field Visits are locked. Only Mohtashim, Farhan, or Anwar can make changes."
			),
			frappe.PermissionError,
		)

	def before_submit(self):
		from tif_customization.tif_customization.field_visit_approval import (
			block_submit_if_pending,
			can_bypass_visit_approval_rules,
			evaluate_approval_requirements,
			apply_pending_approval,
			get_supervisor_user_for_employee,
			notify_supervisor_pending,
		)

		block_submit_if_pending(self)

		# Safety net: same-school / backdate must not submit without approval
		# (covers Desk submit and any path that skipped portal checks).
		if not can_bypass_visit_approval_rules() and not getattr(self.flags, "skip_visit_approval_gate", False):
			school = (
				(self.school_name or "").strip()
				or (getattr(self, "me_school_name", None) or "").strip()
				or (getattr(self, "pending_school_name", None) or "").strip()
			)
			check = evaluate_approval_requirements(
				doc_type=self.type,
				activity_date=self.get_visit_date() or self.visit_date,
				school_name=school,
				visit_by=self.visit_by,
				owner=self.owner or frappe.session.user,
				exclude_name=self.name,
				force_skip=False,
			)
			if check.get("needs_approval"):
				from tif_customization.tif_customization.field_visit_approval import get_approval_request

				req = get_approval_request(self.name)
				# Approved requests may submit; Pending / missing still block
				if req and (req.status or "") == "Approved":
					pass
				else:
					if not req:
						sup = get_supervisor_user_for_employee(user=self.owner or frappe.session.user)
						apply_pending_approval(self, check.get("reasons") or [], supervisor_user=sup)
						notify_supervisor_pending(self, sup)
					frappe.throw(
						_(
							"This visit needs supervisor approval before submit.\n{0}"
						).format("\n".join(check.get("reasons") or [])),
						title=_("Supervisor Approval Required"),
					)

		if self.type in ("Training", "Workshop", "Teachers Training Meeting"):
			self._ensure_feedback_tokens()

	def on_submit(self):
		if self.type in ("Training", "Workshop", "Teachers Training Meeting"):
			self.send_training_feedback_invitations()
		self._assign_field_officer_to_school()
		self._sync_volunteer_registration()

	def on_update_after_submit(self):
		self._sync_volunteer_registration()

	def _sync_volunteer_registration(self):
		if (self.type or "").strip() != "Enrolment of Volunteers":
			return
		try:
			from tif_customization.tif_customization.doctype.volunteer_registration.volunteer_registration import (
				sync_volunteer_from_field_visit,
			)

			sync_volunteer_from_field_visit(self)
		except Exception:
			frappe.log_error(frappe.get_traceback(), "sync_volunteer_registration")

	def _clear_date_typed_as_officer(self):
		"""Visit By is a free-text name field — reject dates typed by mistake."""
		date_like = re.compile(
			r"^(?:"
			r"\d{4}[-/]\d{1,2}[-/]\d{1,2}"
			r"|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}"
			r"|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{2,4}"
			r")$"
		)
		for field in ("visit_by", "me_visit_by", "mt_visit_by", "training_entry_filled_by"):
			val = (self.get(field) or "").strip()
			if val and date_like.match(val):
				self.set(field, None)

	def _assign_field_officer_to_school(self):
		"""When a visit is submitted against a school, assign the visiting FO on School."""
		customer = (self.school_name or "").strip()
		if not customer:
			return
		date_like = re.compile(
			r"^(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{2,4})$"
		)
		staff_name = ""
		for candidate in (self.visit_by, self.me_visit_by, self.mt_visit_by):
			text = (candidate or "").strip()
			if text and not date_like.match(text):
				staff_name = text
				break
		if not staff_name:
			return
		user = None
		# Field Officer master (name1 / name) → User
		if frappe.db.exists("DocType", "Field Officer"):
			user = (
				frappe.db.get_value("Field Officer", {"name1": staff_name, "status": "Active"}, "user")
				or frappe.db.get_value("Field Officer", {"name": staff_name, "status": "Active"}, "user")
			)
			if not user:
				emp = frappe.db.get_value(
					"Employee", {"employee_name": staff_name, "status": "Active"}, "name"
				)
				if emp:
					user = frappe.db.get_value(
						"Field Officer", {"employee": emp, "status": "Active"}, "user"
					)
		if not user:
			user = frappe.db.get_value(
				"Employee", {"employee_name": staff_name, "status": "Active"}, "user_id"
			)
		if not user:
			return
		# Prefer School DocType linked to this Customer.
		if frappe.db.exists("DocType", "School"):
			school_name = frappe.db.get_value("School", {"customer": customer}, "name")
			if school_name and frappe.get_meta("School").has_field("field_officer"):
				current = frappe.db.get_value("School", school_name, "field_officer")
				if current != user:
					frappe.db.set_value(
						"School", school_name, "field_officer", user, update_modified=False
					)
				return
		# Optional Customer custom field if present.
		if frappe.get_meta("Customer").has_field("custom_field_officer"):
			current = frappe.db.get_value("Customer", customer, "custom_field_officer")
			if current != user:
				frappe.db.set_value(
					"Customer", customer, "custom_field_officer", user, update_modified=False
				)

	def _sync_pending_school_name(self):
		"""Keep a readable school title when Customer link is still empty (School Opening)."""
		if not self.meta.has_field("pending_school_name"):
			return
		if (self.school_name or "").strip():
			return
		if (self.pending_school_name or "").strip():
			return
		text = (self.school_additional_remarks or "").strip()
		m = re.search(
			r"Pending school \(School Opening\s+([^)]+)\):\s*(.+?)(?:\n|$)",
			text,
			flags=re.IGNORECASE,
		)
		if not m:
			return
		pending = (m.group(2) or "").strip()
		if pending:
			self.pending_school_name = pending[:500]
		soa = (m.group(1) or "").strip()
		if soa and not (self.reference or "").strip():
			self.reference = soa

	def _validate_training_attendees(self):
		emails = set()
		for row in self.training_attendees or []:
			if not (row.attendee_name or "").strip():
				frappe.throw(_("Attendee Name is required for all training attendees."))
			# Email is optional — only check uniqueness when provided
			if not row.email:
				continue
			email = row.email.strip().lower()
			if email in emails:
				frappe.throw(_("Duplicate attendee email: {0}").format(row.email))
			emails.add(email)

	def _sync_training_attendee_defaults(self):
		"""Fill attendee row training details from header when blank."""
		for row in self.training_attendees or []:
			if not row.school_organization:
				row.school_organization = (
					self.school_name or self.pending_school_name or self.me_school_name
				)
			if not row.training_venue:
				row.training_venue = self.training_venue_name
			if not row.training_date:
				row.training_date = self.training_date
			if not row.trainer_name:
				row.trainer_name = self.training_trainer_name

	def _validate_volunteer_enrolments(self):
		names = set()
		for row in self.volunteer_enrolments or []:
			name = (row.volunteer_name or "").strip()
			if not name:
				frappe.throw(_("Volunteer Name is required for all volunteer rows."))
			key = name.lower()
			if key in names:
				frappe.throw(_("Duplicate volunteer name: {0}").format(row.volunteer_name))
			names.add(key)

	def _validate_ambassador_enrolments(self):
		names = set()
		for row in self.ambassador_enrolments or []:
			name = (row.ambassador_name or "").strip()
			if not name:
				frappe.throw(_("Ambassador Name is required for all ambassador rows."))
			key = name.lower()
			if key in names:
				frappe.throw(_("Duplicate ambassador name: {0}").format(row.ambassador_name))
			names.add(key)

	def _validate_enrolment_participants(self):
		if self.type not in (
			"Enrolment of Participants",
			"Enrolment of Participant in ELP/ TECC/ TTC/ Online Tajweed",
		):
			return
		for row in self.enrolment_participants or []:
			if not (row.participant_name or "").strip():
				frappe.throw(_("Name is required for all enrolment participant rows."))
			if not row.enroll_in_course:
				frappe.throw(_("Enroll in (Course Name) is required for {0}.").format(row.participant_name))
			if (
				row.enroll_in_course == "Other Special Session Offered by TIF"
				and not (row.other_special_session_name or "").strip()
			):
				# Sheet says Not Mandatory — keep optional; no throw
				pass

	def _validate_workshop_attendees(self):
		if self.type not in (
			"Attendance / Registration in One Day / Half day Workshop",
			"Registration of Participant in Workshops",
		):
			return
		emails = set()
		for row in self.workshop_attendees or []:
			if not (row.attendee_name or "").strip():
				frappe.throw(_("Attendee Name is required for all workshop attendee rows."))
			if not row.training_venue:
				row.training_venue = self.training_venue_name
			if not row.training_date:
				row.training_date = self.training_date or self.visit_date
			if row.email:
				email = row.email.strip().lower()
				if email in emails:
					frappe.throw(_("Duplicate attendee email: {0}").format(row.email))
				emails.add(email)

	def _sync_school_contacts(self):
		"""Keep the first contact person in the parent fields for reports / legacy screens."""
		filled = [
			row
			for row in (self.school_contacts or [])
			if (row.person_name or row.contact_number or row.designation)
		]
		for row in filled:
			if row.designation == "Other" and not (row.designation_other or "").strip():
				frappe.throw(
					_("Please specify Other Designation for {0}.").format(
						row.person_name or _("the contact person")
					)
				)
		if filled:
			first = filled[0]
			self.meeting_with = first.person_name
			self.contact_number = first.contact_number
			self.designation = first.designation
			self.designation_other = first.designation_other if first.designation == "Other" else ""
		elif self.designation == "Other" and not (self.designation_other or "").strip():
			frappe.throw(_("Please specify Other Designation."))

	def _ensure_feedback_tokens(self):
		for row in self.training_attendees or []:
			if not row.feedback_token:
				row.feedback_token = random_string(32)

	def send_training_feedback_invitations(self):
		sent = 0
		for row in self.training_attendees or []:
			if not row.email or row.feedback_submitted:
				continue
			if not row.feedback_token:
				row.feedback_token = random_string(32)
				frappe.db.set_value("Training Attendee", row.name, "feedback_token", row.feedback_token)

			link = build_feedback_link(row.feedback_token)
			training_date = row.training_date or self.training_date or ""
			trainer_name = row.trainer_name or self.training_trainer_name or ""
			venue_name = row.training_venue or self.training_venue_name or ""
			subject = _("Training Feedback Request - {0}").format(self.training_session_category or self.name)
			message = f"""
			Dear {row.attendee_name or 'Participant'},<br><br>
			Thank you for attending the training session.<br><br>
			<strong>Training Details:</strong><br>
			- <strong>Date:</strong> {training_date}<br>
			- <strong>Trainer:</strong> {trainer_name}<br>
			- <strong>Venue:</strong> {venue_name}<br>
			- <strong>Session:</strong> {self.training_session_category or ''}<br><br>
			Please share your feedback using the link below:<br>
			<a href="{link}">{link}</a><br><br>
			Best regards,<br>
			<strong>The Ilm Foundation</strong>
			"""
			frappe.sendmail(recipients=[row.email], subject=subject, message=message, delayed=False)
			sent += 1
		return sent
