"""Use Shifa's bilingual Arabic lab result as the default printout for lab tests."""

import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

LAB_PRINT_FORMAT = "Shifa Lab Result"


def setup_laboratory():
	if not frappe.db.exists("Print Format", LAB_PRINT_FORMAT):
		return
	if frappe.get_meta("Lab Test").default_print_format:
		return  # the hospital already chose one
	make_property_setter(
		"Lab Test", None, "default_print_format", LAB_PRINT_FORMAT, "Data", for_doctype=True,
		validate_fields_for_doctype=False,
	)
