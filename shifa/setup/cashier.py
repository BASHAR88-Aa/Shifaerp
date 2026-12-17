"""Cashier shifts: the shift a payment belongs to, and the Arabic closing report as the shift's print."""

from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from shifa.setup.clinical_documents import _default_print_format

SHIFT_PRINT_FORMAT = "Shifa Cashier Shift"

CASHIER_FIELDS = {
	"Payment Entry": [
		{
			"fieldname": "shifa_cashier_shift",
			"fieldtype": "Link",
			"label": "Cashier Shift",
			"options": "Cashier Shift",
			"insert_after": "shifa_inpatient_record",
			"read_only": 1,
			"no_copy": 1,
			"search_index": 1,
			"description": "The open shift of the user who made this payment",
		},
	],
}


def setup_cashier():
	"""Idempotent."""
	create_custom_fields(CASHIER_FIELDS, ignore_validate=True, update=True)
	_default_print_format("Cashier Shift", SHIFT_PRINT_FORMAT)
