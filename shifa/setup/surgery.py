"""Operations: the surgical team and operation report on the Clinical Procedure, and the
anaesthesia fee item. The charges themselves are added when the operation is completed
(shifa.surgery.charges)."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

from shifa.setup.outpatient import _ensure_service_item
from shifa.surgery.checklist import CHECKLIST, PROGRESS_FIELD, SIGN_IN, SIGN_OUT, TIME_OUT


def _chain(items, first_after):
	"""(fieldname, label, insert_after) for checks placed one under the other."""
	after = first_after
	for field, label in items:
		yield field, label, after
		after = field

ANAESTHESIA_ITEM = "أجور التخدير"
PRINT_FORMAT = "Shifa Operation Report"
ANAESTHESIA_TYPES = "\nGeneral Anaesthesia\nSpinal Anaesthesia\nEpidural Anaesthesia\nRegional Block\nLocal Anaesthesia\nSedation"
ASA_CLASSES = "\nASA I\nASA II\nASA III\nASA IV\nASA V\nASA VI"
OPERATION_CATEGORIES = "\nMinor Operation\nIntermediate Operation\nMajor Operation\nSuper Major Operation"

PROCEDURE_FIELDS = {
	"Clinical Procedure": [
		{"fieldname": "shifa_team_section", "fieldtype": "Section Break", "label": "Surgical Team", "insert_after": "notes"},
		{"fieldname": "shifa_assistant", "fieldtype": "Link", "label": "Assistant Surgeon", "options": "Healthcare Practitioner", "ignore_user_permissions": 1, "insert_after": "shifa_team_section"},
		{"fieldname": "shifa_team_column", "fieldtype": "Column Break", "insert_after": "shifa_assistant"},
		{"fieldname": "shifa_anaesthetist", "fieldtype": "Link", "label": "Anaesthetist", "options": "Healthcare Practitioner", "ignore_user_permissions": 1, "insert_after": "shifa_team_column"},
		{"fieldname": "shifa_anaesthesia_type", "fieldtype": "Select", "label": "Anaesthesia", "options": ANAESTHESIA_TYPES, "insert_after": "shifa_anaesthetist"},
		{"fieldname": "shifa_asa_class", "fieldtype": "Select", "label": "ASA Class", "options": ASA_CLASSES, "allow_on_submit": 1, "insert_after": "shifa_anaesthesia_type"},
		{"fieldname": "shifa_urgency", "fieldtype": "Select", "label": "Urgency", "options": "Elective\nUrgent\nEmergency", "default": "Elective", "allow_on_submit": 1, "insert_after": "shifa_asa_class"},
		{"fieldname": "shifa_laterality", "fieldtype": "Select", "label": "Laterality", "options": "Not Applicable\nLeft\nRight\nBilateral", "default": "Not Applicable", "allow_on_submit": 1, "insert_after": "shifa_urgency"},
		# WHO Surgical Safety Checklist (shifa.surgery.checklist): ticked on the submitted operation
		{"fieldname": "shifa_checklist_section", "fieldtype": "Section Break", "label": "Surgical Safety Checklist", "insert_after": "shifa_laterality", "depends_on": "eval:doc.docstatus==1"},
		{"fieldname": "shifa_sign_in_column", "fieldtype": "Column Break", "label": SIGN_IN, "insert_after": "shifa_checklist_section"},
		*[
			{"fieldname": field, "fieldtype": "Check", "label": label, "allow_on_submit": 1, "insert_after": after}
			for field, label, after in _chain(CHECKLIST[SIGN_IN], "shifa_sign_in_column")
		],
		{"fieldname": "shifa_time_out_column", "fieldtype": "Column Break", "label": TIME_OUT, "insert_after": CHECKLIST[SIGN_IN][-1][0]},
		*[
			{"fieldname": field, "fieldtype": "Check", "label": label, "allow_on_submit": 1, "insert_after": after}
			for field, label, after in _chain(CHECKLIST[TIME_OUT], "shifa_time_out_column")
		],
		{"fieldname": "shifa_sign_out_column", "fieldtype": "Column Break", "label": SIGN_OUT, "insert_after": CHECKLIST[TIME_OUT][-1][0]},
		*[
			{"fieldname": field, "fieldtype": "Check", "label": label, "allow_on_submit": 1, "insert_after": after}
			for field, label, after in _chain(CHECKLIST[SIGN_OUT], "shifa_sign_out_column")
		],
		{"fieldname": PROGRESS_FIELD, "fieldtype": "Percent", "label": "Checklist (%)", "read_only": 1, "allow_on_submit": 1, "insert_after": CHECKLIST[SIGN_OUT][-1][0]},
		{"fieldname": "shifa_report_section", "fieldtype": "Section Break", "label": "Operation Report", "insert_after": PROGRESS_FIELD},
		{"fieldname": "shifa_pre_op_diagnosis", "fieldtype": "Small Text", "label": "Pre-operative Diagnosis", "allow_on_submit": 1, "insert_after": "shifa_report_section"},
		{"fieldname": "shifa_post_op_diagnosis", "fieldtype": "Small Text", "label": "Post-operative Diagnosis", "allow_on_submit": 1, "insert_after": "shifa_pre_op_diagnosis"},
		{"fieldname": "shifa_findings", "fieldtype": "Small Text", "label": "Findings", "allow_on_submit": 1, "insert_after": "shifa_post_op_diagnosis"},
		{"fieldname": "shifa_operation_note", "fieldtype": "Text Editor", "label": "Operation Details", "allow_on_submit": 1, "insert_after": "shifa_findings"},
		{"fieldname": "shifa_report_column", "fieldtype": "Column Break", "insert_after": "shifa_operation_note"},
		{"fieldname": "shifa_complications", "fieldtype": "Small Text", "label": "Complications", "allow_on_submit": 1, "insert_after": "shifa_report_column"},
		{"fieldname": "shifa_blood_loss_ml", "fieldtype": "Int", "label": "Estimated Blood Loss (ml)", "allow_on_submit": 1, "insert_after": "shifa_complications"},
		{"fieldname": "shifa_blood_units", "fieldtype": "Int", "label": "Blood Units Transfused", "allow_on_submit": 1, "insert_after": "shifa_blood_loss_ml"},
		{"fieldname": "shifa_specimen_sent", "fieldtype": "Check", "label": "Specimen Sent to Histopathology", "allow_on_submit": 1, "insert_after": "shifa_blood_units"},
		{"fieldname": "shifa_post_op_orders", "fieldtype": "Small Text", "label": "Post-operative Orders", "allow_on_submit": 1, "insert_after": "shifa_specimen_sent"},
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
		{
			"fieldname": "shifa_operation_category",
			"fieldtype": "Select",
			"label": "Operation Category",
			"options": OPERATION_CATEGORIES,
			"insert_after": "shifa_anaesthesia_fee",
			"description": "Minor, intermediate, major or super major: how operations are counted in the Ministry of Health statistics.",
		},
	],
}


def setup_surgery():
	"""Idempotent."""
	if frappe.db.exists("DocType", "Clinical Procedure"):
		create_custom_fields(PROCEDURE_FIELDS, ignore_validate=True, update=True)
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
