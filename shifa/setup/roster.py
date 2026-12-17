"""Duty rosters: a short code and an on-call mark on HRMS Shift Types, the codes of the shifts the
HR setup makes (M, E, N) and two more (a 12-hour day, a night on call), and the roster that made a
Shift Assignment."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from shifa.setup.hr import SHIFTS

# (name, start, end, code, on call)
ROSTER_SHIFTS = [
	(SHIFTS[0][0], SHIFTS[0][1], SHIFTS[0][2], "M", 0),
	(SHIFTS[1][0], SHIFTS[1][1], SHIFTS[1][2], "E", 0),
	(SHIFTS[2][0], SHIFTS[2][1], SHIFTS[2][2], "N", 0),
	("دوام نهاري 12 ساعة", "08:00:00", "20:00:00", "D", 0),
	("خفارة ليلية", "20:00:00", "08:00:00", "OC", 1),
]

ROSTER_FIELDS = {
	"Shift Type": [
		{
			"fieldname": "shifa_code",
			"fieldtype": "Data",
			"label": "Code",
			"insert_after": "end_time",
			"in_list_view": 1,
			"description": "Short code used in duty roster rotation patterns, e.g. M, E, N",
		},
		{
			"fieldname": "shifa_on_call",
			"fieldtype": "Check",
			"label": "On-Call",
			"insert_after": "shifa_code",
			"description": "On-call shifts are exempt from the minimum rest between shifts",
		},
	],
	"Shift Assignment": [
		{
			"fieldname": "shifa_duty_roster",
			"fieldtype": "Link",
			"label": "Duty Roster",
			"options": "Duty Roster",
			"insert_after": "shift_type",
			"read_only": 1,
			"search_index": 1,
		},
	],
}


def setup_roster():
	"""Idempotent: codes are only given to shift types that have none."""
	if not frappe.db.exists("DocType", "Shift Type"):
		return
	create_custom_fields(ROSTER_FIELDS, ignore_validate=True, update=True)
	frappe.clear_cache(doctype="Shift Type")
	for name, start, end, code, on_call in ROSTER_SHIFTS:
		if not frappe.db.exists("Shift Type", name):
			frappe.get_doc(
				{"doctype": "Shift Type", "name": name, "start_time": start, "end_time": end, "shifa_on_call": on_call}
			).insert(ignore_permissions=True)
		taken = frappe.db.get_value("Shift Type", {"shifa_code": code, "name": ("!=", name)})
		if not frappe.db.get_value("Shift Type", name, "shifa_code") and not taken:
			frappe.db.set_value("Shift Type", name, {"shifa_code": code, "shifa_on_call": on_call}, update_modified=False)
