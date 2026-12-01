# Copyright (c) 2023, Frappe and contributors
# For license information, please see license.txt

import json
from datetime import timedelta

import frappe
import requests
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, format_date, format_datetime, format_time, get_datetime, nowdate

from lms.lms.doctype.lms_batch.lms_batch import authenticate
from lms.lms.doctype.lms_live_class.recurrence import validate_batch_boundaries


class LMSLiveClass(Document):
	def after_insert(self):
		self.create_calendar_event()

	def on_update(self):
		if not self.event or self.status == "Cancelled":
			return

		if (
			not self.has_value_changed("date")
			and not self.has_value_changed("time")
			and not self.has_value_changed("duration")
			and not self.has_value_changed("title")
			and not self.has_value_changed("timezone")
		):
			return

		self._update_linked_event()

	def after_delete(self):
		if self.event:
			frappe.delete_doc("Event", self.event, force=True)

	def get_participants(self):
		participants = frappe.get_all("LMS Batch Enrollment", {"batch": self.batch_name}, pluck="member")
		instructors = frappe.get_all(
			"Course Instructor", {"parenttype": "LMS Batch", "parent": self.batch_name}, pluck="instructor"
		)
		participants.append(frappe.session.user)
		participants.extend(instructors)
		return list(set(participants))

	def build_event_description(self):
		description = f"A Live Class has been scheduled on {format_date(self.date, 'medium')} at {format_time(self.time, 'hh:mm a')}."
		if self.join_url:
			description += f" Click on this link to join. {self.join_url}. \n\n"
		if self.description:
			description += f"{self.description}"
		return description

	def _update_linked_event(self):
		event = frappe.get_doc("Event", self.event)
		start = f"{self.date} {self.time}"

		event.subject = f"Live Class on {self.title}"
		event.starts_on = start
		event.ends_on = get_datetime(start) + timedelta(minutes=cint(self.duration))
		event.description = self.build_event_description()

		event.save(ignore_permissions=True)

	def create_calendar_event(self):
		if self.conferencing_provider == "Google Meet":
			calendar = frappe.db.get_value(
				"LMS Google Meet Settings", self.google_meet_account, "google_calendar"
			)
		else:
			calendar = frappe.db.get_value(
				"Google Calendar", {"user": frappe.session.user, "enable": 1}, "name"
			)

		if not calendar:
			frappe.throw(
				_(
					"No calendar is configured for the conferencing provider. Please set up a calendar to create events."
				)
			)

		if calendar:
			event = self.create_event()
			frappe.db.set_value(self.doctype, self.name, "event", event.name)
			self.add_event_participants(event, calendar)
			self.sync_with_google_calendar(event, calendar)

			if self.conferencing_provider == "Google Meet":
				self.add_video_conferencing_to_event(event)

	def create_event(self):
		start = f"{self.date} {self.time}"

		event = frappe.new_doc("Event")
		event.update(
			{
				"doctype": "Event",
				"subject": f"Live Class on {self.title}",
				"event_type": "Public",
				"starts_on": start,
				"ends_on": get_datetime(start) + timedelta(minutes=cint(self.duration)),
			}
		)

		event.save()
		return event

	def add_event_participants(self, event, calendar, add_video_conferencing=False):
		for participant in self.get_participants():
			email = participant
			if not email or "@" not in email:
				user_email = frappe.db.get_value("User", participant, "email")
				if user_email and "@" in user_email:
					email = user_email
			frappe.get_doc(
				{
					"doctype": "Event Participants",
					"reference_doctype": "User",
					"reference_docname": participant,
					"email": email,
					"parent": event.name,
					"parenttype": "Event",
					"parentfield": "event_participants",
				}
			).save()

	def sync_with_google_calendar(self, event, calendar):
		event.reload()
		cal_id = frappe.db.get_value("Google Calendar", calendar, "google_calendar_id")
		if not isinstance(cal_id, str) or not cal_id.strip() or ("@" not in cal_id and cal_id != "primary"):
			cal_id = "primary"
		update_data = {
			"sync_with_google_calendar": 1,
			"google_calendar": calendar,
			"google_calendar_id": cal_id,
			"description": self.build_event_description(),
		}
		if self.conferencing_provider == "Google Meet":
			update_data["add_video_conferencing"] = 1
		event.update(update_data)
		try:
			event.save()
		except Exception as e:
			frappe.log_error(f"Failed syncing live class event with Google Calendar: {e}", "Google Calendar Sync")
			frappe.msgprint(_("Warning: Could not sync with Google Calendar: {0}").format(str(e)), indicator="orange", alert=True)

	def add_video_conferencing_to_event(self, event):
		event.reload()
		event.update(
			{
				"add_video_conferencing": 1,
			}
		)
		event.save()
		event.reload()
		google_meet_link = event.google_meet_link
		if google_meet_link:
			frappe.db.set_value(
				self.doctype,
				self.name,
				{
					"start_url": google_meet_link,
					"join_url": google_meet_link,
				},
			)


def send_live_class_reminder():
	classes = frappe.get_all(
		"LMS Live Class",
		{
			"date": nowdate(),
			"status": ["!=", "Cancelled"],
		},
		["name", "batch_name", "title", "date", "time"],
	)

	for live_class in classes:
		students = frappe.get_all(
			"LMS Batch Enrollment",
			{"batch": live_class.batch_name},
			["member", "member_name"],
		)
		for student in students:
			send_mail(live_class, student)


def send_mail(live_class, student):
	subject = _("Your class on {0} is today").format(live_class.title)
	template = "live_class_reminder"

	args = {
		"student_name": student.member_name,
		"title": live_class.title,
		"date": live_class.date,
		"time": live_class.time,
		"batch_name": live_class.batch_name,
	}

	frappe.sendmail(
		recipients=student.member,
		subject=subject,
		template=template,
		args=args,
		header=[_(f"Class Reminder: {live_class.title}"), "orange"],
	)


def update_attendance():
	past_live_classes = frappe.get_all(
		"LMS Live Class",
		{
			"uuid": ["is", "set"],
			"attendees": ["is", "not set"],
			"conferencing_provider": ["!=", "Google Meet"],
			"status": ["!=", "Cancelled"],
		},
		["name", "uuid", "zoom_account"],
	)

	for live_class in past_live_classes:
		attendance_data = get_attendance(live_class)
		create_attendance(live_class, attendance_data)
		update_attendees_count(live_class, attendance_data)


def get_attendance(live_class):
	headers = {
		"Authorization": "Bearer " + authenticate(live_class.zoom_account),
		"content-type": "application/json",
	}

	encoded_uuid = requests.utils.quote(live_class.uuid, safe="")
	response = requests.get(
		f"https://api.zoom.us/v2/past_meetings/{encoded_uuid}/participants", headers=headers
	)

	if response.status_code != 200:
		frappe.throw(
			_("Failed to fetch attendance data from Zoom for class {0}: {1}").format(
				live_class, response.text
			)
		)

	data = response.json()
	return data.get("participants", [])


def create_attendance(live_class, data):
	for participant in data:
		doc = frappe.new_doc("LMS Live Class Participant")
		doc.live_class = live_class.name
		doc.member = participant.get("user_email")
		doc.joined_at = get_datetime(participant.get("join_time"))
		doc.left_at = get_datetime(participant.get("leave_time"))
		doc.duration = get_minutes(participant.get("duration"))
		doc.insert()


def update_attendees_count(live_class, data):
	frappe.db.set_value("LMS Live Class", live_class.name, "attendees", len(data))


def get_minutes(duration_in_seconds):
	if duration_in_seconds:
		return int(duration_in_seconds) // 60
	return 0


def can_manage_live_class(batch_name=None, user=None):
	"""Return True if user is an administrator, moderator, evaluator, or batch instructor."""
	user = user or frappe.session.user
	if user == "Administrator":
		return True

	roles = frappe.get_roles(user)
	if any(r in roles for r in ("System Manager", "Moderator", "Batch Evaluator")):
		return True

	if "Instructor" in roles:
		if not batch_name:
			return True
		return bool(
			frappe.db.exists(
				"Course Instructor",
				{"parenttype": "LMS Batch", "parent": batch_name, "instructor": user},
			)
		)

	return False


@frappe.whitelist()
def cancel_live_class(name: str):
	"""Cancel a single LMS Live Class occurrence and remove its linked calendar event."""
	doc = frappe.get_doc("LMS Live Class", name)
	if not can_manage_live_class(doc.batch_name):
		frappe.throw(_("You do not have permission to cancel this live class."), frappe.PermissionError)

	if doc.status == "Cancelled":
		return doc

	linked_event = doc.event
	doc.status = "Cancelled"
	doc.event = None
	doc.save(ignore_permissions=True)

	if linked_event and frappe.db.exists("Event", linked_event):
		try:
			frappe.delete_doc("Event", linked_event, force=True, ignore_permissions=True)
		except Exception as e:
			frappe.log_error(f"Failed deleting event {linked_event} on cancel: {e}", "Live Class Cancel")

	return doc


@frappe.whitelist()
def reschedule_live_class(
	name: str,
	date: str,
	time: str,
	duration: int | None = None,
	timezone: str | None = None,
):
	"""Reschedule a single LMS Live Class occurrence and sync its calendar/Zoom meeting."""
	doc = frappe.get_doc("LMS Live Class", name)
	if not can_manage_live_class(doc.batch_name):
		frappe.throw(_("You do not have permission to reschedule this live class."), frappe.PermissionError)

	if doc.batch_name:
		batch_dates = frappe.db.get_value(
			"LMS Batch", doc.batch_name, ["start_date", "end_date"], as_dict=True
		)
		if batch_dates:
			from frappe.utils import getdate

			validate_batch_boundaries(
				[getdate(date)],
				batch_dates.get("start_date"),
				batch_dates.get("end_date"),
			)

	doc.date = date
	doc.time = time
	if duration is not None:
		doc.duration = cint(duration)
	if timezone:
		doc.timezone = timezone
	if doc.status == "Cancelled":
		doc.status = "Scheduled"

	if doc.conferencing_provider == "Zoom" and doc.meeting_id and doc.zoom_account:
		try:
			headers = {
				"Authorization": "Bearer " + authenticate(doc.zoom_account),
				"content-type": "application/json",
			}
			payload = {
				"start_time": format_datetime(f"{doc.date} {doc.time}", "yyyy-MM-ddTHH:mm:ssZ"),
				"duration": cint(doc.duration),
				"timezone": doc.timezone,
			}
			requests.patch(
				f"https://api.zoom.us/v2/meetings/{doc.meeting_id}",
				headers=headers,
				data=json.dumps(payload),
			)
		except Exception as e:
			frappe.log_error(f"Failed updating Zoom meeting {doc.meeting_id}: {e}", "Live Class Reschedule")

	doc.save(ignore_permissions=True)
	if not doc.event:
		doc.create_calendar_event()
		doc.reload()

	return doc


def has_permission(doc, ptype="read", user=None):
	user = user or frappe.session.user
	if can_manage_live_class(getattr(doc, "batch_name", None), user):
		return True

	if ptype not in ("read", "select", "print"):
		return False

	return frappe.db.exists(
		"LMS Batch Enrollment",
		{"batch": doc.batch_name, "member": user},
	)


def get_permission_query_conditions(user=None):
	"""List-read counterpart of has_permission above.

	has_permission is never consulted on a list or report query, so without this
	the enrolment check is enforced on the single-doc read and dropped on the
	list read — which is how every batch's Zoom `start_url` was readable by any
	authenticated user.
	"""
	user = user or frappe.session.user
	if user == "Administrator":
		return ""

	roles = frappe.get_roles(user)
	if any(r in roles for r in ("System Manager", "Moderator", "Batch Evaluator")):
		return ""

	escaped = frappe.db.escape(user)
	if "Instructor" in roles:
		return f"""(`tabLMS Live Class`.batch_name in (
			select parent from `tabCourse Instructor` where parenttype = 'LMS Batch' and instructor = {escaped}
		) or `tabLMS Live Class`.batch_name in (
			select batch from `tabLMS Batch Enrollment` where member = {escaped}
		))"""

	return f"""(`tabLMS Live Class`.batch_name in (
		select batch from `tabLMS Batch Enrollment` where member = {escaped}
	))"""
