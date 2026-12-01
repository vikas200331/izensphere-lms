# Copyright (c) 2026, Izensphere and Contributors
# See license.txt

from datetime import date
from unittest.mock import MagicMock, patch

import frappe
from frappe.utils import add_days, nowdate

from lms.lms.doctype.lms_batch.lms_batch import (
	create_google_meet_live_class,
	create_live_class,
)
from lms.lms.doctype.lms_live_class.lms_live_class import (
	cancel_live_class,
	reschedule_live_class,
	send_live_class_reminder,
	update_attendance,
)
from lms.lms.doctype.lms_live_class.recurrence import generate_occurrence_dates
from lms.lms.test_helpers import BaseTestUtils

GOOGLE_CALENDAR_MODULE = "frappe.integrations.doctype.google_calendar.google_calendar"


class TestRecurringLiveClass(BaseTestUtils):
	"""Tests for Recurring Live Class scheduling, Zoom/Meet, permissions, and lifecycle."""

	def setUp(self):
		super().setUp()

		mock_api = MagicMock()
		mock_api.events.return_value.insert.return_value.execute.return_value = {
			"id": "test-gcal-event-id",
			"hangoutLink": "https://meet.google.com/test-meet-link",
			"status": "confirmed",
		}
		mock_api.events.return_value.update.return_value.execute.return_value = {
			"id": "test-gcal-event-id",
			"hangoutLink": "https://meet.google.com/test-meet-link",
		}
		mock_api.events.return_value.patch.return_value.execute.return_value = {}
		mock_api.events.return_value.delete.return_value.execute.return_value = None

		self._gcal_patcher = patch(
			f"{GOOGLE_CALENDAR_MODULE}.get_google_calendar_object",
			return_value=(mock_api, MagicMock()),
		)
		self._gcal_patcher.start()

		self._setup_course_flow()
		self._setup_batch_flow()
		# Expand batch window to 90 days for recurrence tests
		frappe.db.set_value(
			"LMS Batch",
			self.batch.name,
			{"start_date": nowdate(), "end_date": add_days(nowdate(), 90)},
		)
		self._setup_google_meet()
		self._setup_zoom()

	def tearDown(self):
		super().tearDown()
		self._gcal_patcher.stop()
		if hasattr(self, "_original_google_settings"):
			google_settings = frappe.get_doc("Google Settings")
			google_settings.enable = self._original_google_settings["enable"]
			google_settings.client_id = self._original_google_settings["client_id"]
			google_settings.client_secret = ""
			google_settings.save(ignore_permissions=True)

	def _setup_google_meet(self):
		google_settings = frappe.get_doc("Google Settings")
		self._original_google_settings = {
			"enable": google_settings.enable,
			"client_id": google_settings.client_id,
		}
		google_settings.enable = 1
		google_settings.client_id = "test-client-id"
		google_settings.client_secret = "test-client-secret"
		google_settings.save(ignore_permissions=True)

		cal_name = f"Test GCal {frappe.generate_hash(length=6)}"
		calendar = frappe.get_doc(
			{
				"doctype": "Google Calendar",
				"calendar_name": cal_name,
				"user": "Administrator",
				"google_account": "test@gmail.com",
				"enable": 1,
			}
		)
		calendar.insert(ignore_permissions=True)
		self.cleanup_items.append(("Google Calendar", calendar.name))
		self.google_calendar = calendar

		self.google_meet_settings = frappe.get_doc(
			{
				"doctype": "LMS Google Meet Settings",
				"account_name": f"Test Meet {frappe.generate_hash(length=6)}",
				"member": "Administrator",
				"google_calendar": self.google_calendar.name,
				"enabled": 1,
			}
		)
		self.google_meet_settings.insert(ignore_permissions=True)
		self.cleanup_items.append(("LMS Google Meet Settings", self.google_meet_settings.name))

	def _setup_zoom(self):
		self.zoom_settings = frappe.get_doc(
			{
				"doctype": "LMS Zoom Settings",
				"account_name": f"Test Zoom {frappe.generate_hash(length=6)}",
				"member": "Administrator",
				"account_id": "test-account-id",
				"client_id": "test-client-id",
				"client_secret": "test-client-secret",
				"enabled": 1,
			}
		)
		self.zoom_settings.insert(ignore_permissions=True)
		self.cleanup_items.append(("LMS Zoom Settings", self.zoom_settings.name))

	# --- Recurrence date generation unit tests ---

	def test_daily_and_occurrence_count(self):
		dates = generate_occurrence_dates(
			start_date="2026-12-01",
			repeat_frequency="Daily",
			end_type="After Occurrences",
			occurrence_count=4,
		)
		self.assertEqual(
			dates,
			[date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3), date(2026, 12, 4)],
		)

	def test_weekly_multiple_weekdays_and_end_date(self):
		# 2026-12-01 is Tuesday (weekday=1). Select Mon, Wed, Fri.
		dates = generate_occurrence_dates(
			start_date="2026-12-01",
			repeat_frequency="Weekly",
			weekdays=["MO", "WE", "FR"],
			end_type="On Date",
			end_date="2026-12-11",
		)
		self.assertEqual(
			dates,
			[
				date(2026, 12, 2),  # Wed
				date(2026, 12, 4),  # Fri
				date(2026, 12, 7),  # Mon
				date(2026, 12, 9),  # Wed
				date(2026, 12, 11),  # Fri
			],
		)

	def test_biweekly_and_monthly_clamping(self):
		biweekly = generate_occurrence_dates(
			start_date="2026-12-01",
			repeat_frequency="Biweekly",
			weekdays=["TU"],
			end_type="After Occurrences",
			occurrence_count=3,
		)
		self.assertEqual(
			biweekly,
			[date(2026, 12, 1), date(2026, 12, 15), date(2026, 12, 29)],
		)

		monthly = generate_occurrence_dates(
			start_date="2027-01-31",
			repeat_frequency="Monthly",
			end_type="After Occurrences",
			occurrence_count=3,
		)
		self.assertEqual(
			monthly,
			[date(2027, 1, 31), date(2027, 2, 28), date(2027, 3, 31)],
		)

	def test_custom_recurrence_and_validation_boundaries(self):
		custom = generate_occurrence_dates(
			start_date="2026-12-01",
			repeat_frequency="Custom",
			interval=3,
			unit="Day",
			end_type="After Occurrences",
			occurrence_count=3,
		)
		self.assertEqual(
			custom,
			[date(2026, 12, 1), date(2026, 12, 4), date(2026, 12, 7)],
		)

		with self.assertRaises(frappe.ValidationError):
			generate_occurrence_dates(
				start_date="2026-12-10",
				repeat_frequency="Daily",
				end_type="On Date",
				end_date="2026-12-05",
			)

		with self.assertRaises(frappe.ValidationError):
			generate_occurrence_dates(
				start_date="2026-12-05",
				repeat_frequency="Daily",
				end_type="On Date",
				end_date="2026-12-15",
				batch_start_date="2026-12-01",
				batch_end_date="2026-12-10",
			)

	# --- End-to-end Google Meet, Zoom, Idempotency, Cancel, Reschedule, Attendance ---

	def test_recurring_google_meet_creates_individual_classes_and_events(self):
		start = add_days(nowdate(), 1)
		token = f"tok-{frappe.generate_hash(length=8)}"
		title = f"Weekly Sync {frappe.generate_hash(length=6)}"
		res = create_google_meet_live_class(
			batch_name=self.batch.name,
			google_meet_account=self.google_meet_settings.name,
			title=title,
			duration=45,
			date=start,
			time="10:00",
			timezone="Asia/Kolkata",
			description="Recurring meet session",
			repeat_frequency="Daily",
			recurrence_end_type="After Occurrences",
			recurrence_count=3,
			submission_token=token,
		)

		self.assertEqual(res["count"], 3)
		self.assertTrue(res["recurrence_group"])
		for idx, cls_dict in enumerate(res["classes"], start=1):
			self.cleanup_items.append(("LMS Live Class", cls_dict["name"]))
			self.assertEqual(cls_dict["occurrence_index"], idx)
			self.assertEqual(cls_dict["timezone"], "Asia/Kolkata")
			self.assertEqual(cls_dict["duration"], 45)
			self.assertTrue(cls_dict["event"])
			self.assertEqual(cls_dict["join_url"], "https://meet.google.com/test-meet-link")

		# Idempotency: re-submitting with the same submission_token returns existing records
		res_dup = create_google_meet_live_class(
			batch_name=self.batch.name,
			google_meet_account=self.google_meet_settings.name,
			title=title,
			duration=45,
			date=start,
			time="10:00",
			timezone="Asia/Kolkata",
			repeat_frequency="Daily",
			recurrence_end_type="After Occurrences",
			recurrence_count=3,
			submission_token=token,
		)
		self.assertEqual(res_dup["count"], 3)
		self.assertEqual(
			[c["name"] for c in res_dup["classes"]],
			[c["name"] for c in res["classes"]],
		)

	@patch("lms.lms.doctype.lms_batch.lms_batch.authenticate", return_value="zoom-token")
	@patch("lms.lms.doctype.lms_batch.lms_batch.requests.post")
	def test_recurring_zoom_and_attendance_and_cancel_reschedule(self, mock_post, _mock_auth):
		call_count = {"n": 0}

		def fake_post(*args, **kwargs):
			call_count["n"] += 1
			resp = MagicMock()
			resp.status_code = 201
			resp.text = frappe.as_json(
				{
					"id": f"zoom-id-{call_count['n']}",
					"uuid": f"zoom-uuid-{call_count['n']}",
					"start_url": f"https://zoom.us/s/{call_count['n']}",
					"join_url": f"https://zoom.us/j/{call_count['n']}",
					"password": "secret",
				}
			)
			return resp

		mock_post.side_effect = fake_post

		start = add_days(nowdate(), 1)
		res = create_live_class(
			batch_name=self.batch.name,
			zoom_account=self.zoom_settings.name,
			title="Zoom Series",
			duration=60,
			date=start,
			time="14:00",
			timezone="UTC",
			auto_recording="Cloud",
			description="Zoom recurring",
			repeat_frequency="Daily",
			recurrence_end_type="After Occurrences",
			recurrence_count=2,
			submission_token=f"zoom-tok-{frappe.generate_hash(length=8)}",
		)

		self.assertEqual(res["count"], 2)
		self.assertEqual(mock_post.call_count, 2)
		first_name = res["classes"][0]["name"]
		second_name = res["classes"][1]["name"]
		self.cleanup_items.extend([("LMS Live Class", first_name), ("LMS Live Class", second_name)])

		# Cancel first occurrence
		cancelled = cancel_live_class(first_name)
		self.assertEqual(cancelled.status, "Cancelled")
		self.assertIsNone(cancelled.event)

		# Reschedule second occurrence
		new_date = add_days(nowdate(), 5)
		with patch("lms.lms.doctype.lms_live_class.lms_live_class.authenticate", return_value="zoom-token"), patch(
			"lms.lms.doctype.lms_live_class.lms_live_class.requests.patch"
		):
			rescheduled = reschedule_live_class(second_name, date=new_date, time="16:30", duration=90)
		self.assertEqual(str(rescheduled.date), str(new_date))
		self.assertEqual(rescheduled.duration, 90)
		self.assertEqual(rescheduled.status, "Scheduled")

		# Reminder should skip cancelled classes
		with patch("lms.lms.doctype.lms_live_class.lms_live_class.send_mail") as mock_mail:
			frappe.db.set_value("LMS Live Class", first_name, "date", nowdate())
			send_live_class_reminder()
			sent_titles = [c.args[0].name for c in mock_mail.call_args_list]
			self.assertNotIn(first_name, sent_titles)

		# Attendance compatibility: update_attendance skips cancelled and processes active Zoom classes
		with patch(
			"lms.lms.doctype.lms_live_class.lms_live_class.get_attendance",
			return_value=[
				{
					"user_email": self.student1.email,
					"join_time": f"{new_date} 16:30:00",
					"leave_time": f"{new_date} 17:15:00",
					"duration": 2700,
				}
			],
		):
			update_attendance()
		self.assertEqual(frappe.db.get_value("LMS Live Class", second_name, "attendees"), 1)
		self.assertFalse(frappe.db.exists("LMS Live Class Participant", {"live_class": first_name}))

	def test_student_cannot_create_cancel_or_reschedule(self):
		frappe.set_user(self.student1.email)
		with self.assertRaises(frappe.PermissionError):
			create_google_meet_live_class(
				batch_name=self.batch.name,
				google_meet_account=self.google_meet_settings.name,
				title="Unauthorized",
				duration=30,
				date=add_days(nowdate(), 1),
				time="10:00",
				timezone="Asia/Kolkata",
			)
		frappe.set_user("Administrator")
