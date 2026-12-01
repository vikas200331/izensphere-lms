# Copyright (c) 2022, Frappe and contributors
# For license information, please see license.txt

import base64
import json
from datetime import timedelta

import frappe
import requests
from frappe import _
from frappe.desk.doctype.notification_log.notification_log import make_notification_logs
from frappe.model.document import Document
from frappe.utils import add_days, cint, format_datetime, get_time, nowdate, getdate

from lms.lms.utils import (
	format_timezone,
	generate_slug,
	get_assignment_details,
	get_instructors,
	get_lesson_index,
	get_lesson_url,
	get_lms_route,
	get_quiz_details,
	guest_access_allowed,
	update_payment_record,
)


class LMSBatch(Document):
	def validate(self):
		self.validate_published()
		self.calculate_expiry_date()
		self._validate_mandatory()
		self.validate_seats_left()
		self.validate_batch_end_date()
		self.validate_batch_time()
		self.validate_duplicate_courses()
		self.validate_payments_app()
		self.validate_amount_and_currency()
		self.validate_duplicate_assessments()
		self.validate_timetable()
		self.validate_evaluation_end_date()
		self.validate_conferencing_provider()

	def validate_published(self):
		published_changed = False
		if self.is_new() and cint(self.published) == 1:
			published_changed = True
		elif not self.is_new() and cint(self.published) != cint(self.get_doc_before_save().get("published")):
			published_changed = True

		if published_changed:
			if "Principal" not in frappe.get_roles() and "System Manager" not in frappe.get_roles():
				frappe.throw(_("Only a Principal can publish or unpublish a batch."))

	def on_update(self):
		if self.has_value_changed("published") and self.published:
			frappe.enqueue(send_notification_for_published_batch, batch=self)

	def autoname(self):
		if not self.name and self.title:
			self.name = generate_slug(self.title, "LMS Batch")

	def validate_batch_end_date(self):
		if self.end_date < self.start_date:
			frappe.throw(_("Batch end date cannot be before the batch start date"))

	def validate_batch_time(self):
		if self.start_time and self.end_time:
			if get_time(self.start_time) >= get_time(self.end_time):
				frappe.throw(_("Batch start time cannot be greater than or equal to end time."))

	def calculate_expiry_date(self):
		# If batch does not have validity, try to inherit from first course
		if not self.validity_days and self.courses:
			course_doc = frappe.get_doc("LMS Course", self.courses[0].course)
			if course_doc.validity_days:
				self.validity_days = course_doc.validity_days

		if self.start_date and self.validity_days:
			self.expiry_date = add_days(self.start_date, cint(self.validity_days))
		else:
			self.expiry_date = None

		# Validate against course expiry dates
		if self.expiry_date and self.courses:
			for row in self.courses:
				course_expiry = frappe.db.get_value("LMS Course", row.course, "expiry_date")
				if course_expiry and getdate(self.expiry_date) > getdate(course_expiry):
					frappe.throw(_("Batch expiry date cannot extend beyond Course ({0}) expiry date: {1}").format(row.course, course_expiry))

	def validate_duplicate_courses(self):
		courses = [row.course for row in self.courses]
		duplicates = {course for course in courses if courses.count(course) > 1}
		if len(duplicates):
			title = frappe.db.get_value("LMS Course", next(iter(duplicates)), "title")
			frappe.throw(_("Course {0} has already been added to this batch.").format(frappe.bold(title)))

	def validate_payments_app(self):
		if self.paid_batch:
			installed_apps = frappe.get_installed_apps()
			if "payments" not in installed_apps:
				documentation_link = "https://docs.frappe.io/learning/setting-up-payment-gateway"
				frappe.throw(
					_(
						"Please install the Payments App to create a paid batch. Refer to the documentation for more details. {0}"
					).format(documentation_link)
				)

	def validate_amount_and_currency(self):
		if self.paid_batch and (not self.amount or not self.currency):
			frappe.throw(_("Amount and currency are required for paid batches."))

	def validate_duplicate_assessments(self):
		assessments = [row.assessment_name for row in self.assessment]
		for assessment in self.assessment:
			if assessments.count(assessment.assessment_name) > 1:
				title = frappe.db.get_value(assessment.assessment_type, assessment.assessment_name, "title")
				frappe.throw(
					_("Assessment {0} has already been added to this batch.").format(frappe.bold(title))
				)

	def validate_evaluation_end_date(self):
		if self.evaluation_end_date and self.evaluation_end_date < self.end_date:
			frappe.throw(_("Evaluation end date cannot be less than the batch end date."))

	def validate_seats_left(self):
		if cint(self.seat_count) < 0:
			frappe.throw(_("Seat count cannot be negative."))

		students = frappe.db.count("LMS Batch Enrollment", {"batch": self.name})
		if cint(self.seat_count) and cint(self.seat_count) < students:
			frappe.throw(_("There are no seats available in this batch."))

	def validate_timetable(self):
		for schedule in self.timetable:
			if schedule.start_time and schedule.end_time:
				if get_time(schedule.start_time) > get_time(schedule.end_time) or get_time(
					schedule.start_time
				) == get_time(schedule.end_time):
					frappe.throw(
						_("Row #{0} Start time cannot be greater than or equal to end time.").format(
							schedule.idx
						)
					)

				if get_time(schedule.start_time) < get_time(self.start_time) or get_time(
					schedule.start_time
				) > get_time(self.end_time):
					frappe.throw(
						_("Row #{0} Start time cannot be outside the batch duration.").format(schedule.idx)
					)

				if get_time(schedule.end_time) < get_time(self.start_time) or get_time(
					schedule.end_time
				) > get_time(self.end_time):
					frappe.throw(
						_("Row #{0} End time cannot be outside the batch duration.").format(schedule.idx)
					)

			if schedule.date < self.start_date or schedule.date > self.end_date:
				frappe.throw(_("Row #{0} Date cannot be outside the batch duration.").format(schedule.idx))

	def validate_conferencing_provider(self):
		if self.is_new() or not self.conferencing_provider:
			return

		if self.conferencing_provider == "Google Meet":
			if not self.google_meet_account:
				frappe.throw(_("Please select a Google Meet account for this batch."))

			google_meet_settings = frappe.get_doc("LMS Google Meet Settings", self.google_meet_account)
			if not google_meet_settings.enabled:
				frappe.throw(
					_(
						"The selected Google Meet account is disabled. Please enable it or select another account."
					)
				)

			if not google_meet_settings.google_calendar:
				frappe.throw(
					_("The selected Google Meet account does not have a Google Calendar configured.")
				)

		elif self.conferencing_provider == "Zoom":
			if not self.zoom_account:
				frappe.throw(_("Please select a Zoom account for this batch."))

	def on_payment_authorized(self, payment_status):
		if payment_status in ["Authorized", "Completed"]:
			update_payment_record("LMS Batch", self.name)


def send_notification_for_published_batch(batch):
	send_notification = frappe.db.get_single_value("LMS Settings", "send_notification_for_published_batches")
	if not send_notification:
		return

	if not batch.published:
		return
	if batch.notification_sent:
		return

	if send_notification == "Email":
		send_email_notification_for_published_batch(batch)
	else:
		send_system_notification_for_published_batch(batch)


def send_email_notification_for_published_batch(batch):
	brand_name = frappe.db.get_single_value("Website Settings", "app_name")
	brand_logo = frappe.db.get_single_value("Website Settings", "banner_image")
	subject = _("A new course has been published on {0}").format(brand_name)
	template = "published_batch_notification"
	students = frappe.get_all("User", {"enabled": 1}, pluck="name")
	instructors = get_instructors("LMS Batch", batch.name)

	args = {
		"brand_logo": brand_logo,
		"brand_name": brand_name,
		"title": batch.title,
		"short_introduction": batch.description,
		"start_date": batch.start_date,
		"end_date": batch.end_date,
		"start_time": batch.start_time,
		"medium": batch.medium,
		"timezone": format_timezone(batch.timezone, batch.start_date),
		"instructors": instructors,
		"batch_url": frappe.utils.get_url(get_lms_route(f"batches/{batch.name}")),
	}

	frappe.sendmail(
		recipients=instructors,
		bcc=students,
		subject=subject,
		template=template,
		args=args,
	)
	frappe.db.set_value("LMS Batch", batch.name, "notification_sent", 1)


def send_system_notification_for_published_batch(batch):
	students = frappe.get_all("User", {"enabled": 1}, pluck="name")
	instructors = frappe.get_all("Course Instructor", {"parent": batch.name}, pluck="instructor")
	instructor_name = frappe.db.get_value("User", instructors[0], "full_name")
	notification = frappe._dict(
		{
			"subject": _("{0} has published a new batch {1}").format(
				frappe.bold(instructor_name), frappe.bold(batch.title)
			),
			"email_content": _(
				"A new batch '{0}' has been published that might interest you. Check it out!"
			).format(batch.title),
			"document_type": "LMS Batch",
			"document_name": batch.name,
			"from_user": instructors[0] if instructors else None,
			"type": "Alert",
			"link": get_lms_route(f"batches/{batch.name}"),
		}
	)
	make_notification_logs(notification, students)
	frappe.db.set_value("LMS Batch", batch.name, "notification_sent", 1)


def _check_live_class_permission(batch_name: str):
	from lms.lms.doctype.lms_live_class.lms_live_class import can_manage_live_class

	if not can_manage_live_class(batch_name):
		frappe.throw(_("You do not have permission to create a live class."), frappe.PermissionError)


def _prepare_live_class_schedule(batch_name: str, date: str, time: str, title: str, kwargs: dict):
	"""Validate permissions, idempotency, batch boundaries, and expand recurrence dates."""
	from frappe.utils import cint
	from lms.lms.doctype.lms_live_class.recurrence import (
		format_weekdays,
		generate_occurrence_dates,
		parse_weekdays,
	)

	_check_live_class_permission(batch_name)

	submission_token = (kwargs.get("submission_token") or "").strip() or None
	repeat_frequency = kwargs.get("repeat_frequency") or "Does not repeat"

	if submission_token:
		existing = frappe.get_all(
			"LMS Live Class",
			filters={"submission_token": submission_token},
			fields=["name", "recurrence_group", "date", "time", "title"],
			order_by="occurrence_index asc, date asc",
		)
		if existing:
			if repeat_frequency == "Does not repeat" and len(existing) == 1:
				return {"existing_result": frappe.get_doc("LMS Live Class", existing[0].name)}
			return {
				"existing_result": {
					"recurrence_group": existing[0].recurrence_group,
					"count": len(existing),
					"classes": [frappe.get_doc("LMS Live Class", row.name).as_dict() for row in existing],
				}
			}

	batch_dates = (
		frappe.db.get_value("LMS Batch", batch_name, ["start_date", "end_date"], as_dict=True)
		if batch_name
		else None
	)
	batch_start = batch_dates.get("start_date") if batch_dates else None
	batch_end = batch_dates.get("end_date") if batch_dates else None

	weekdays_raw = kwargs.get("recurrence_weekdays")
	parsed_weekdays = parse_weekdays(weekdays_raw)
	weekdays_str = format_weekdays(parsed_weekdays)

	occurrence_dates = generate_occurrence_dates(
		start_date=date,
		repeat_frequency=repeat_frequency,
		weekdays=parsed_weekdays,
		end_type=kwargs.get("recurrence_end_type") or "On Date",
		end_date=kwargs.get("recurrence_end_date"),
		occurrence_count=kwargs.get("recurrence_count"),
		interval=cint(kwargs.get("recurrence_interval") or 1),
		unit=kwargs.get("recurrence_unit") or "Week",
		batch_start_date=batch_start,
		batch_end_date=batch_end,
	)

	# Prevent duplicate scheduled sessions at the exact same batch/date/time/title
	occ_date_strs = [d.isoformat() for d in occurrence_dates]
	duplicates = frappe.get_all(
		"LMS Live Class",
		filters={
			"batch_name": batch_name,
			"date": ["in", occ_date_strs],
			"time": time,
			"title": title,
			"status": ["!=", "Cancelled"],
		},
		pluck="date",
	)
	if duplicates:
		frappe.throw(
			_("A live class titled '{0}' is already scheduled on {1} at {2}.").format(
				title, ", ".join(str(d) for d in duplicates), time
			)
		)

	is_recurring = repeat_frequency != "Does not repeat"
	recurrence_group = frappe.generate_hash(length=12) if is_recurring else None

	recurrence_meta = {
		"status": "Scheduled",
		"repeat_frequency": repeat_frequency,
		"recurrence_interval": cint(kwargs.get("recurrence_interval") or 1) if repeat_frequency == "Custom" else 1,
		"recurrence_unit": (kwargs.get("recurrence_unit") or "Week") if repeat_frequency == "Custom" else None,
		"recurrence_weekdays": weekdays_str or None,
		"recurrence_end_type": (kwargs.get("recurrence_end_type") or "On Date") if is_recurring else None,
		"recurrence_end_date": kwargs.get("recurrence_end_date") if is_recurring else None,
		"recurrence_count": cint(kwargs.get("recurrence_count") or 0) if is_recurring else None,
		"recurrence_group": recurrence_group,
		"submission_token": submission_token,
	}

	return {
		"existing_result": None,
		"occurrence_dates": occ_date_strs,
		"is_recurring": is_recurring,
		"recurrence_group": recurrence_group,
		"recurrence_meta": recurrence_meta,
	}


def _create_single_zoom_live_class(
	batch_name: str,
	zoom_account: str,
	title: str,
	duration: int,
	date: str,
	time: str,
	timezone: str,
	auto_recording: str,
	description: str = None,
	extra_fields: dict = None,
):
	payload = {
		"topic": title,
		"start_time": format_datetime(f"{date} {time}", "yyyy-MM-ddTHH:mm:ssZ"),
		"duration": duration,
		"agenda": description,
		"timezone": timezone,
		"settings": {
			"private_meeting": True,
			"auto_recording": "none" if auto_recording == "No Recording" else auto_recording.lower(),
		},
	}
	headers = {
		"Authorization": "Bearer " + authenticate(zoom_account),
		"content-type": "application/json",
	}
	response = requests.post(
		"https://api.zoom.us/v2/users/me/meetings", headers=headers, data=json.dumps(payload)
	)

	if response.status_code == 201:
		data = json.loads(response.text)
		doc_data = {
			"doctype": "LMS Live Class",
			"start_url": data.get("start_url"),
			"join_url": data.get("join_url"),
			"meeting_id": data.get("id"),
			"uuid": data.get("uuid"),
			"title": title,
			"host": frappe.session.user,
			"date": date,
			"time": time,
			"duration": duration,
			"timezone": timezone,
			"batch_name": batch_name,
			"password": data.get("password"),
			"description": description,
			"auto_recording": auto_recording,
			"conferencing_provider": "Zoom",
			"zoom_account": zoom_account,
		}
		if extra_fields:
			doc_data.update(extra_fields)
		class_details = frappe.get_doc(doc_data)
		class_details.save()
		class_details.reload()
		return class_details
	else:
		frappe.throw(_("Error creating live class. Please try again. {0}").format(response.text))


@frappe.whitelist()
def create_live_class(
	batch_name: str,
	zoom_account: str,
	title: str,
	duration: int,
	date: str,
	time: str,
	timezone: str,
	auto_recording: str,
	description: str = None,
	**kwargs
):
	schedule = _prepare_live_class_schedule(batch_name, date, time, title, kwargs)
	if schedule.get("existing_result") is not None:
		return schedule["existing_result"]

	created = []
	for idx, occ_date in enumerate(schedule["occurrence_dates"], start=1):
		extra = dict(schedule["recurrence_meta"])
		extra["occurrence_index"] = idx if schedule["is_recurring"] else None
		doc = _create_single_zoom_live_class(
			batch_name=batch_name,
			zoom_account=zoom_account,
			title=title,
			duration=duration,
			date=occ_date,
			time=time,
			timezone=timezone,
			auto_recording=auto_recording,
			description=description,
			extra_fields=extra,
		)
		created.append(doc)

	if not schedule["is_recurring"]:
		return created[0]

	return {
		"recurrence_group": schedule["recurrence_group"],
		"count": len(created),
		"classes": [c.as_dict() for c in created],
	}


@frappe.whitelist()
def create_google_meet_live_class(
	batch_name: str,
	google_meet_account: str,
	title: str,
	duration: int,
	date: str,
	time: str,
	timezone: str,
	description: str = None,
	**kwargs
):
	schedule = _prepare_live_class_schedule(batch_name, date, time, title, kwargs)
	if schedule.get("existing_result") is not None:
		return schedule["existing_result"]

	google_meet_settings = frappe.get_doc("LMS Google Meet Settings", google_meet_account)
	if not google_meet_settings.enabled:
		frappe.throw(_("Please enable the Google Meet account to use this feature."))

	if not google_meet_settings.google_calendar:
		frappe.throw(
			_(
				"The Google Meet account does not have a Google Calendar configured. Please set up a Google Calendar first."
			)
		)

	created = []
	for idx, occ_date in enumerate(schedule["occurrence_dates"], start=1):
		doc_data = {
			"doctype": "LMS Live Class",
			"title": title,
			"host": frappe.session.user,
			"date": occ_date,
			"time": time,
			"duration": duration,
			"timezone": timezone,
			"description": description,
			"batch_name": batch_name,
			"conferencing_provider": "Google Meet",
			"google_meet_account": google_meet_account,
		}
		doc_data.update(schedule["recurrence_meta"])
		doc_data["occurrence_index"] = idx if schedule["is_recurring"] else None
		class_details = frappe.get_doc(doc_data)
		class_details.save()
		class_details.reload()
		created.append(class_details)

	if not schedule["is_recurring"]:
		return created[0]

	return {
		"recurrence_group": schedule["recurrence_group"],
		"count": len(created),
		"classes": [c.as_dict() for c in created],
	}


def authenticate(zoom_account):
	zoom = frappe.get_doc("LMS Zoom Settings", zoom_account)
	if not zoom.enabled:
		frappe.throw(_("Please enable the zoom account to use this feature."))

	authenticate_url = (
		f"https://zoom.us/oauth/token?grant_type=account_credentials&account_id={zoom.account_id}"
	)

	headers = {
		"Authorization": "Basic "
		+ base64.b64encode(
			bytes(
				zoom.client_id + ":" + zoom.get_password(fieldname="client_secret", raise_exception=False),
				encoding="utf8",
			)
		).decode()
	}
	response = requests.request("POST", authenticate_url, headers=headers)
	return response.json()["access_token"]


@frappe.whitelist()
def get_batch_timetable(batch: str):
	roles = frappe.get_roles()
	is_batch_student = frappe.db.exists(
		"LMS Batch Enrollment", {"batch": batch, "member": frappe.session.user}
	)
	is_admin = "Moderator" in roles or "Batch Evaluator" in roles
	if not (is_batch_student or is_admin):
		frappe.throw(
			_("You do not have permission to access announcements for this batch."), frappe.PermissionError
		)

	timetable = frappe.get_all(
		"LMS Batch Timetable",
		filters={"parent": batch},
		fields=[
			"reference_doctype",
			"reference_docname",
			"date",
			"start_time",
			"end_time",
			"milestone",
			"name",
			"idx",
			"parent",
		],
		order_by="date",
	)

	show_live_class = frappe.db.get_value("LMS Batch", batch, "show_live_class")
	if show_live_class:
		live_classes = get_live_classes(batch)
		timetable.extend(live_classes)

	timetable = get_timetable_details(timetable)
	return timetable


def get_live_classes(batch):
	live_classes = frappe.get_all(
		"LMS Live Class",
		{"batch_name": batch},
		["name", "title", "date", "time as start_time", "duration", "join_url as url"],
		order_by="date",
	)
	for class_ in live_classes:
		class_.end_time = class_.start_time + timedelta(minutes=class_.duration)
		class_.reference_doctype = "LMS Live Class"
		class_.reference_docname = class_.name
		class_.icon = "icon-call"

	return live_classes


def get_timetable_details(timetable):
	for entry in timetable:
		entry.title = frappe.db.get_value(entry.reference_doctype, entry.reference_docname, "title")
		assessment = frappe._dict({"assessment_name": entry.reference_docname})

		if entry.reference_doctype == "Course Lesson":
			course = frappe.db.get_value(entry.reference_doctype, entry.reference_docname, "course")
			entry.url = get_lesson_url(course, get_lesson_index(entry.reference_docname))

			entry.completed = (
				True
				if frappe.db.exists(
					"LMS Course Progress",
					{
						"lesson": entry.reference_docname,
						"member": frappe.session.user,
						"status": "Complete",
					},
				)
				else False
			)

		elif entry.reference_doctype == "LMS Quiz":
			entry.url = "/quizzes"
			details = get_quiz_details(assessment, frappe.session.user)
			entry.update(details)

		elif entry.reference_doctype == "LMS Assignment":
			details = get_assignment_details(assessment, frappe.session.user)
			entry.update(details)

	timetable = sorted(timetable, key=lambda k: k["date"])
	return timetable


def send_batch_start_reminder():
	batches = frappe.get_all(
		"LMS Batch",
		{"start_date": add_days(nowdate(), 1), "published": 1},
		[
			"name",
			"title",
			"start_date",
			"start_time",
			"medium",
			"show_live_class",
			"evaluation",
			"evaluation_end_date",
		],
	)

	for batch in batches:
		students = frappe.get_all("LMS Batch Enrollment", {"batch": batch.name}, ["member", "member_name"])
		for student in students:
			send_mail(batch, student)


def send_mail(batch, student):
	if batch.show_live_class:
		subject = _("Your batch {0} is starting tomorrow").format(batch.title)
		template = "batch_start_reminder"
	else:
		subject = _("You're enrolled in {0} – start whenever you're ready").format(batch.title)
		template = "batch_start_reminder_recorded"

	args = {
		"student_name": student.member_name,
		"title": batch.title,
		"start_date": batch.start_date,
		"start_time": batch.start_time,
		"medium": batch.medium,
		"name": batch.name,
		"evaluation": batch.evaluation,
		"evaluation_end_date": batch.evaluation_end_date,
	}

	frappe.sendmail(
		recipients=student.member,
		subject=subject,
		template=template,
		args=args,
		header=[_(f"Batch Start Reminder: {batch.title}"), "orange"],
	)


def has_permission(doc, ptype="read", user=None):
	user = user or frappe.session.user
	if user == "Guest" and not guest_access_allowed():
		return False

	roles = frappe.get_roles(user)
	if "Moderator" in roles or "Batch Evaluator" in roles:
		return True

	if ptype not in ("read", "select", "print"):
		return False

	is_enrolled = frappe.db.exists("LMS Batch Enrollment", {"batch": doc.name, "member": user})
	if is_enrolled:
		return True

	is_batch_published = frappe.db.get_value("LMS Batch", doc.name, "published")
	if is_batch_published:
		return True

	return False


def get_permission_query_conditions(user=None):
	"""List-read counterpart of has_permission above: published, or enrolled."""
	user = user or frappe.session.user
	if user == "Administrator":
		return ""

	if user == "Guest" and not guest_access_allowed():
		return "1 = 0"

	roles = frappe.get_roles(user)
	if "Moderator" in roles or "Batch Evaluator" in roles:
		return ""

	escaped = frappe.db.escape(user)
	return f"""(`tabLMS Batch`.published = 1 or `tabLMS Batch`.name in (
		select batch from `tabLMS Batch Enrollment` where member = {escaped}
	))"""
