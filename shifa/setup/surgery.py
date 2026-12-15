"""Operations: the surgical team and operation report on the Clinical Procedure, and the
anaesthesia fee item. The charges themselves are added when the operation is completed
(shifa.surgery.charges)."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

from shifa.setup.outpatient import _ensure_service_item

ANAESTHESIA_ITEM = "أجور التخدير"
PRINT_FORMAT = "Shifa Operation Report"
ANAESTHESIA_TYPES = "\nGeneral Anaesthesia\nSpinal Anaesthesia\nEpidural Anaesthesia\nLocal Anaesthesia\nSedation"

PROCEDURE_FIELDS = {
	"Clinical Procedure": [
		{"fieldname": "shifa_team_section", "fieldtype": "Section Break", "label": "Surgical Team", "insert_after": "notes"},
		{"fieldname": "shifa_assistant", "fieldtype": "Link", "label": "Assistant Surgeon", "options": "Healthcare Practitioner", "ignore_user_permissions": 1, "insert_after": "shifa_team_section"},
		{"fieldname": "shifa_team_column", "fieldtype": "Column Break", "insert_after": "shifa_assistant"},
		{"fieldname": "shifa_anaesthetist", "fieldtype": "Link", "label": "Anaesthetist", "options": "Healthcare Practitioner", "ignore_user_permissions": 1, "insert_after": "shifa_team_column"},
		{"fieldname": "shifa_anaesthesia_type", "fieldtype": "Select", "label": "Anaesthesia", "options": ANAESTHESIA_TYPES, "insert_after": "shifa_anaesthetist"},
		{"fieldname": "shifa_report_section", "fieldtype": "Section Break", "label": "Operation Report", "insert_after": "shifa_anaesthesia_type"},
		{"fieldname": "shifa_findings", "fieldtype": "Small Text", "label": "Findings", "allow_on_submit": 1, "insert_after": "shifa_report_section"},
		{"fieldname": "shifa_operation_note", "fieldtype": "Text Editor", "label": "Operation Details", "allow_on_submit": 1, "insert_after": "shifa_findings"},
		{"fieldname": "shifa_post_op_orders", "fieldtype": "Small Text", "label": "Post-operative Orders", "allow_on_submit": 1, "insert_after": "shifa_operation_note"},
		{"fieldname": "shifa_charges_section", "fieldtype": "Section Break", "label": "Operation Charges", "insert_after": "shifa_post_op_orders", "collapsible": 1},
		{"fieldname": "shifa_surgery_charges", "fieldtype": "Table", "label": "Operation Charges", "options": "Surgery Charge", "read_only": 1, "allow_on_submit": 1, "insert_after": "shifa_charges_section"},
	],
	"Clinical Procedure Template": [
		{
			"fieldname": "shifa_anaesthesia_fee",
			"fieldtype": "Currency",
			"label": "Anaesthesia Fee",
			"insert_after": "rate",
			"description": "Billed for the anaesthetist when an operation of this kind is completed with one.",
		},
	],
}


def setup_surgery():
	"""Idempotent."""
	if frappe.db.exists("DocType", "Clinical Procedure"):
		create_custom_fields(PROCEDURE_FIELDS, ignore_validate=True)
	if frappe.db.exists("Item Group", "Services"):
		_ensure_service_item(ANAESTHESIA_ITEM)
	_default_print_format()


def _default_print_format():
	if not frappe.db.exists("Print Format", PRINT_FORMAT) or frappe.get_meta("Clinical Procedure").default_print_format:
		return
	make_property_setter(
		"Clinical Procedure", None, "default_print_format", PRINT_FORMAT, "Data", for_doctype=True,
		validate_fields_for_doctype=False,
	)
