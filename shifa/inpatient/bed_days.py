"""How many bed days an occupancy is billed for, one rule for the invoice and the statement.

Shifa Settings > Bed Days:
- Calendar Days (default): every calendar day the patient is in the bed counts, so admitted on
  the 6th at 10:00 and discharged on the 8th at 03:35 is 3 days (6th, 7th, 8th).
- Started 24 Hours: each started 24 hours is a day (that stay is 2 days).
- Exact Hours: hours / 24 (that stay is 1.73 days).
"""

import math

import frappe
from frappe.utils import date_diff, flt, get_datetime, now_datetime, time_diff_in_hours

CALENDAR_DAYS = "Calendar Days"
STARTED_24_HOURS = "Started 24 Hours"
EXACT_HOURS = "Exact Hours"


def bed_day_rule():
	return frappe.db.get_single_value("Shifa Settings", "bed_day_rule") or CALENDAR_DAYS


def bed_days(check_in, check_out=None, rule=None):
	"""Days in bed, minimum one."""
	rule = rule or bed_day_rule()
	start, end = get_datetime(check_in), get_datetime(check_out or now_datetime())
	if rule == CALENDAR_DAYS:
		return max(1, date_diff(end.date(), start.date()) + 1)
	days = flt(time_diff_in_hours(end, start)) / 24
	if rule == STARTED_24_HOURS:
		days = math.ceil(days - 1e-6)
	return max(1, flt(days, 2))
