"""Emergency department defaults on top of Marley's Emergency Record: an ED fee item and an ED ward."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

from shifa.emergency_room.triage import CASE_TYPES, ESI_LEVELS, LAMA, REFERRED

EMERGENCY_ITEM = "كشفية طوارئ"
ED_BED_TYPE = "سرير طوارئ"
ED_BED_ITEM = "أجور سرير طوارئ"
ED_WARD = "ردهة الطوارئ"
ED_BEDS = 6


def setup_emergency():
	"""Idempotent. Needs the item groups and UOMs the ERPNext setup wizard creates."""
	setup_triage_and_medico_legal()
	if not frappe.db.exists("Item Group", "Services"):
		return
	if not frappe.db.exists("Item", EMERGENCY_ITEM):
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": EMERGENCY_ITEM,
				"item_name": EMERGENCY_ITEM,
				"item_group": "Services",
				"stock_uom": "Nos" if frappe.db.exists("UOM", "Nos") else frappe.db.get_single_value("Stock Settings", "stock_uom"),
				"is_stock_item": 0,
				"is_sales_item": 1,
			}
		).insert(ignore_permissions=True)
	if not frappe.db.get_single_value("Shifa Settings", "emergency_item"):
		frappe.db.set_single_value("Shifa Settings", "emergency_item", EMERGENCY_ITEM)

	_ensure_bed_type()
	for company in frappe.get_all("Company", pluck="name"):
		_ensure_ward(company)
	setup_er_medicines()


# Medicines given in the ED, each recorded as given by the nurse (shifa.emergency_room.medicines).
MEDICINE_FIELDS = {
	"Medication Request": [
		{"fieldname": "shifa_given_by", "fieldtype": "Link", "label": "Given By", "options": "User", "read_only": 1, "insert_after": "qty_invoiced"},
		{"fieldname": "shifa_given_at", "fieldtype": "Datetime", "label": "Given At", "read_only": 1, "insert_after": "shifa_given_by"},
	],
	"Emergency Record": [
		{"fieldname": "shifa_medicines_section", "fieldtype": "Section Break", "label": "Medicines Given", "insert_after": "nursing_snapshot"},
		{"fieldname": "shifa_medicines_html", "fieldtype": "HTML", "label": "Medicines", "insert_after": "shifa_medicines_section"},
	],
}


def setup_er_medicines():
	"""Idempotent."""
	if frappe.db.exists("DocType", "Emergency Record"):
		create_custom_fields(MEDICINE_FIELDS, ignore_validate=True)


def _ensure_bed_type():
	if frappe.db.exists("Healthcare Service Unit Type", ED_BED_TYPE):
		return
	uom = "Day" if frappe.db.exists("UOM", "Day") else "Nos"
	doc = frappe.new_doc("Healthcare Service Unit Type")
	doc.update(
		{
			"service_unit_type": ED_BED_TYPE,
			"is_billable": 1,
			"item_code": ED_BED_ITEM,
			"item_group": "Services",
			"uom": uom,
			"rate": 0,
			"inpatient_occupancy": 1,
			"no_of_hours": 24,
			"minimum_billable_qty": 1,
		}
	)
	doc.insert(ignore_permissions=True)


def _ensure_ward(company):
	from shifa.inpatient.ward import create_ward

	if frappe.db.exists("Healthcare Service Unit", {"healthcare_service_unit_name": ED_WARD, "company": company}):
		return
	create_ward(ED_WARD, ED_BED_TYPE, ED_BEDS, company)


ESI_OPTIONS = "\n" + "\n".join(ESI_LEVELS)
TRIAGE_FIELDS = {
	"Emergency Record": [
		# ESI triage from the vital signs (shifa.emergency_room.triage)
		{"fieldname": "shifa_triage_section", "fieldtype": "Section Break", "label": "Triage Vital Signs", "insert_after": "vital_signs_html"},
		{"fieldname": "shifa_systolic_bp", "fieldtype": "Int", "label": "Systolic BP", "insert_after": "shifa_triage_section"},
		{"fieldname": "shifa_diastolic_bp", "fieldtype": "Int", "label": "Diastolic BP", "insert_after": "shifa_systolic_bp"},
		{"fieldname": "shifa_pulse", "fieldtype": "Int", "label": "Pulse (bpm)", "insert_after": "shifa_diastolic_bp"},
		{"fieldname": "shifa_triage_column_1", "fieldtype": "Column Break", "insert_after": "shifa_pulse"},
		{"fieldname": "shifa_respiratory_rate", "fieldtype": "Int", "label": "Respiratory Rate", "insert_after": "shifa_triage_column_1"},
		{"fieldname": "shifa_spo2", "fieldtype": "Int", "label": "SpO2 (%)", "insert_after": "shifa_respiratory_rate"},
		{"fieldname": "shifa_temperature", "fieldtype": "Float", "label": "Temperature (°C)", "precision": "1", "insert_after": "shifa_spo2"},
		{"fieldname": "shifa_triage_column_2", "fieldtype": "Column Break", "insert_after": "shifa_temperature"},
		{"fieldname": "shifa_gcs", "fieldtype": "Int", "label": "GCS (3-15)", "default": "15", "insert_after": "shifa_triage_column_2"},
		{"fieldname": "shifa_pain_score", "fieldtype": "Select", "label": "Pain (0-10)", "options": "\n" + "\n".join(str(i) for i in range(11)), "insert_after": "shifa_gcs"},
		{"fieldname": "shifa_triage_column_3", "fieldtype": "Column Break", "insert_after": "shifa_pain_score"},
		{"fieldname": "shifa_suggested_esi", "fieldtype": "Select", "label": "Suggested ESI Level", "options": ESI_OPTIONS, "read_only": 1, "insert_after": "shifa_triage_column_3", "description": "From the vital signs and GCS"},
		{"fieldname": "shifa_esi_level", "fieldtype": "Select", "label": "ESI Level", "options": ESI_OPTIONS, "insert_after": "shifa_suggested_esi", "in_list_view": 1, "in_standard_filter": 1, "description": "The level decided by the triage staff; starts as the suggestion"},
		# medico-legal cases
		{"fieldname": "shifa_case_section", "fieldtype": "Section Break", "label": "Case Type and Medico-Legal", "insert_after": "chief_complaint"},
		{"fieldname": "shifa_case_type", "fieldtype": "Select", "label": "Case Type", "options": "\n".join(CASE_TYPES), "default": "Medical", "insert_after": "shifa_case_section", "in_standard_filter": 1},
		{"fieldname": "shifa_brought_by", "fieldtype": "Data", "label": "Brought By / Companion", "insert_after": "shifa_case_type"},
		{"fieldname": "shifa_companion_phone", "fieldtype": "Data", "label": "Companion Phone", "options": "Phone", "insert_after": "shifa_brought_by"},
		{"fieldname": "shifa_case_column", "fieldtype": "Column Break", "insert_after": "shifa_companion_phone"},
		{"fieldname": "shifa_medico_legal", "fieldtype": "Check", "label": "Medico-Legal Case", "insert_after": "shifa_case_column", "in_standard_filter": 1, "bold": 1},
		{"fieldname": "shifa_police_report_number", "fieldtype": "Data", "label": "Police Report No.", "insert_after": "shifa_medico_legal", "depends_on": "shifa_medico_legal"},
		{"fieldname": "shifa_police_station", "fieldtype": "Data", "label": "Police Station", "insert_after": "shifa_police_report_number", "depends_on": "shifa_medico_legal"},
		{"fieldname": "shifa_police_notified_at", "fieldtype": "Datetime", "label": "Police Notified At", "insert_after": "shifa_police_station", "depends_on": "shifa_medico_legal"},
		# door-to-doctor
		{"fieldname": "shifa_doctor_seen_at", "fieldtype": "Datetime", "label": "Seen by Doctor", "insert_after": "medical_department", "description": "Set when the attending doctor is named; correct it if the doctor saw the patient earlier"},
		# disposition
		{"fieldname": "shifa_transfer_facility", "fieldtype": "Data", "label": "Transferred To", "insert_after": "disposition_notes", "depends_on": "eval:doc.disposition=='Transferred'"},
	],
}
DISPOSITIONS = "\nDischarged\nAdmitted\nTransferred\n" + REFERRED + "\nLeft Without Being Seen\n" + LAMA + "\nDeceased"


def setup_triage_and_medico_legal():
	"""Idempotent."""
	if not frappe.db.exists("DocType", "Emergency Record"):
		return
	create_custom_fields(TRIAGE_FIELDS, ignore_validate=True, update=True)
	make_property_setter(
		"Emergency Record", "disposition", "options", DISPOSITIONS, "Text", validate_fields_for_doctype=False
	)
