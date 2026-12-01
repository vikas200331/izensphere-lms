# Copyright (c) 2026, Izensphere and contributors
# For license information, please see license.txt

import calendar
from datetime import date, timedelta

import frappe
from frappe import _
from frappe.utils import cint, getdate

MAX_OCCURRENCES = 100

WEEKDAY_MAP = {
	"MO": 0,
	"MON": 0,
	"MONDAY": 0,
	"0": 0,
	"TU": 1,
	"TUE": 1,
	"TUESDAY": 1,
	"1": 1,
	"WE": 2,
	"WED": 2,
	"WEDNESDAY": 2,
	"2": 2,
	"TH": 3,
	"THU": 3,
	"THURSDAY": 3,
	"3": 3,
	"FR": 4,
	"FRI": 4,
	"FRIDAY": 4,
	"4": 4,
	"SA": 5,
	"SAT": 5,
	"SATURDAY": 5,
	"5": 5,
	"SU": 6,
	"SUN": 6,
	"SUNDAY": 6,
	"6": 6,
}

WEEKDAY_CODES = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]

VALID_FREQUENCIES = (
	"Does not repeat",
	"Daily",
	"Weekly",
	"Biweekly",
	"Monthly",
	"Custom",
)
VALID_UNITS = ("Day", "Week", "Month")
VALID_END_TYPES = ("On Date", "After Occurrences")


def parse_weekdays(weekdays) -> list[int]:
	"""Normalize weekday inputs (list or comma-separated string) to sorted unique ints 0..6."""
	if not weekdays:
		return []

	if isinstance(weekdays, str):
		raw_items = [item.strip() for item in weekdays.split(",") if item.strip()]
	elif isinstance(weekdays, (list, tuple, set)):
		raw_items = [str(item).strip() for item in weekdays if str(item).strip()]
	else:
		frappe.throw(_("Invalid weekdays format."))

	parsed = set()
	for item in raw_items:
		key = item.upper()
		if key not in WEEKDAY_MAP:
			frappe.throw(_("Invalid weekday value: {0}").format(item))
		parsed.add(WEEKDAY_MAP[key])

	return sorted(parsed)


def format_weekdays(weekday_ints: list[int]) -> str:
	"""Format sorted weekday integers (0..6) as comma-separated codes (MO,WE,FR)."""
	return ",".join(WEEKDAY_CODES[d] for d in sorted(set(weekday_ints)) if 0 <= d <= 6)


def add_months(source_date: date, months: int, anchor_day: int | None = None) -> date:
	"""Advance a date by `months`, clamping day-of-month to the target month's length."""
	target_day = anchor_day or source_date.day
	month_index = source_date.month - 1 + months
	year = source_date.year + month_index // 12
	month = month_index % 12 + 1
	last_day = calendar.monthrange(year, month)[1]
	return date(year, month, min(target_day, last_day))


def validate_batch_boundaries(
	occurrence_dates: list[date],
	batch_start_date=None,
	batch_end_date=None,
):
	"""Ensure all generated occurrence dates fall within the batch start and end dates."""
	if not occurrence_dates:
		return

	b_start = getdate(batch_start_date) if batch_start_date else None
	b_end = getdate(batch_end_date) if batch_end_date else None

	if b_start and occurrence_dates[0] < b_start:
		frappe.throw(
			_("Class date ({0}) cannot be before the batch start date ({1}).").format(
				occurrence_dates[0], b_start
			)
		)

	if b_end and occurrence_dates[-1] > b_end:
		frappe.throw(
			_("Class occurrence date ({0}) cannot exceed the batch end date ({1}).").format(
				occurrence_dates[-1], b_end
			)
		)


def generate_occurrence_dates(
	start_date,
	repeat_frequency: str = "Does not repeat",
	weekdays=None,
	end_type: str = "On Date",
	end_date=None,
	occurrence_count: int | None = None,
	interval: int = 1,
	unit: str = "Week",
	batch_start_date=None,
	batch_end_date=None,
) -> list[date]:
	"""Generate validated occurrence dates for a single or recurring live class."""
	if not start_date:
		frappe.throw(_("Please select a start date."))

	start = getdate(start_date)
	freq = repeat_frequency or "Does not repeat"

	if freq not in VALID_FREQUENCIES:
		frappe.throw(_("Invalid repeat frequency: {0}").format(freq))

	if freq == "Does not repeat":
		dates = [start]
		validate_batch_boundaries(dates, batch_start_date, batch_end_date)
		return dates

	end_type = end_type or "On Date"
	if end_type not in VALID_END_TYPES:
		frappe.throw(_("Invalid recurrence end condition: {0}").format(end_type))

	parsed_end_date = None
	max_count = None

	if end_type == "On Date":
		if not end_date:
			frappe.throw(_("Please select a recurrence end date."))
		parsed_end_date = getdate(end_date)
		if parsed_end_date < start:
			frappe.throw(_("Recurrence end date cannot be earlier than the start date."))
	else:
		max_count = cint(occurrence_count)
		if max_count < 1:
			frappe.throw(_("Number of occurrences must be at least 1."))
		if max_count > MAX_OCCURRENCES:
			frappe.throw(
				_("Number of occurrences cannot exceed {0}.").format(MAX_OCCURRENCES)
			)

	step_interval = cint(interval) if freq == "Custom" else 1
	if step_interval < 1:
		frappe.throw(_("Recurrence interval must be at least 1."))

	if freq == "Daily":
		eff_unit = "Day"
		eff_interval = 1
	elif freq == "Weekly":
		eff_unit = "Week"
		eff_interval = 1
	elif freq == "Biweekly":
		eff_unit = "Week"
		eff_interval = 2
	elif freq == "Monthly":
		eff_unit = "Month"
		eff_interval = 1
	else:  # Custom
		eff_unit = unit or "Week"
		if eff_unit not in VALID_UNITS:
			frappe.throw(_("Invalid recurrence unit: {0}").format(eff_unit))
		eff_interval = step_interval

	selected_weekdays = parse_weekdays(weekdays)
	if eff_unit == "Week" and not selected_weekdays:
		selected_weekdays = [start.weekday()]

	dates: list[date] = []

	def should_continue(candidate: date) -> bool:
		if len(dates) >= MAX_OCCURRENCES:
			return False
		if end_type == "On Date":
			return candidate <= parsed_end_date
		return len(dates) < max_count

	if eff_unit == "Day":
		current = start
		while should_continue(current):
			dates.append(current)
			current = current + timedelta(days=eff_interval)

	elif eff_unit == "Week":
		# Anchor weeks to the Monday of `start`'s week so multi-weekday selections
		# within the first week (on or after `start`) are included in order.
		week_monday = start - timedelta(days=start.weekday())
		week_offset = 0
		while True:
			week_start = week_monday + timedelta(weeks=week_offset * eff_interval)
			if end_type == "On Date" and week_start > parsed_end_date:
				break
			if end_type == "After Occurrences" and len(dates) >= max_count:
				break
			if len(dates) >= MAX_OCCURRENCES:
				break

			for wd in selected_weekdays:
				candidate = week_start + timedelta(days=wd)
				if candidate < start:
					continue
				if not should_continue(candidate):
					break
				dates.append(candidate)

			week_offset += 1
			if week_offset > 520:  # safety guard (~10 years)
				break

	elif eff_unit == "Month":
		anchor_day = start.day
		month_offset = 0
		while True:
			candidate = add_months(start, month_offset * eff_interval, anchor_day=anchor_day)
			if not should_continue(candidate):
				break
			dates.append(candidate)
			month_offset += 1

	if not dates:
		frappe.throw(
			_("No class occurrences fall within the selected date range and recurrence rule.")
		)

	if end_type == "On Date" and len(dates) >= MAX_OCCURRENCES:
		# Check if there would have been more dates past MAX_OCCURRENCES
		# Allow up to MAX_OCCURRENCES cleanly, or inform if truncated.
		pass

	validate_batch_boundaries(dates, batch_start_date, batch_end_date)
	return dates
