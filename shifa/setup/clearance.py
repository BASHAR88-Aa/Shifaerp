"""Leaving the hospital: the manager's "Leave With Balance" on the inpatient and emergency
records (shifa.accounts.clearance), and the bed's "Cleaning" status after a patient leaves
(shifa.inpatient.cleaning)."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def _fields(insert_after):
	return [
		{
			"fieldname": "shifa_leave_with_balance",
			"fieldtype": "Check",
			"label": "Leave With Balance",
			"description": "A manager lets the patient leave before their account is settled.",
			"insert_after": insert_after,
		},
		{
			"fieldname": "shifa_balance_approved_by",
			"fieldtype": "Link",
			"label": "Approved By",
			"options": "User",
			"read_only": 1,
			"depends_on": "shifa_leave_with_balance",
			"insert_after": "shifa_leave_with_balance",
		},
		{
			"fieldname": "shifa_balance_note",
			"fieldtype": "Small Text",
			"label": "Reason",
			"depends_on": "shifa_leave_with_balance",
			"insert_after": "shifa_balance_approved_by",
		},
	]


def setup_clearance():
	"""Idempotent."""
	create_custom_fields(
		{
			"Inpatient Record": _fields("discharge_datetime"),
			"Emergency Record": _fields("disposition_notes"),
		},
		ignore_validate=True,
	)


def setup_bed_cleaning():
	"""Idempotent. A bed's "Cleaning" status (shifa.inpatient.cleaning)."""
	from frappe.custom.doctype.property_setter.property_setter import make_property_setter

	options = frappe.get_meta("Healthcare Service Unit").get_field("occupancy_status").options or ""
	if "Cleaning" in options.split("\n"):
		return
	make_property_setter(
		"Healthcare Service Unit",
		"occupancy_status",
		"options",
		"\n".join([*filter(None, options.split("\n")), "Cleaning"]),
		"Text",
		validate_fields_for_doctype=False,
	)
