"""Clearance before discharge: the manager's "Leave With Balance" on the inpatient and emergency
records (shifa.accounts.clearance)."""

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
