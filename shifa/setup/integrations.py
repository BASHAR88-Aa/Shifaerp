"""Phase twenty: Dhamani (the Health Insurance Authority), laboratory analyzers, PACS and the AI
assistant. The fields they add to ERPNext and Marley documents, and the imaging modalities with
the seeded exams mapped to them. Idempotent: what the hospital changed is kept."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

DHAMANI_CATEGORIES = [
	"Public Sector Employee",
	"Retired",
	"Private Sector Employee",
	"Family Member",
	"Student",
	"Social Protection / Low Income",
	"Voluntary",
	"Other",
]

DHAMANI_FIELDS = {
	"Patient": [
		{
			"fieldname": "shifa_dhamani_beneficiary",
			"fieldtype": "Data",
			"label": "Dhamani Beneficiary No.",
			"insert_after": "shifa_mother_key",
			"in_standard_filter": 1,
			"search_index": 1,
			"description": "The beneficiary number of the Health Insurance Authority (Dhamani).",
		},
		{
			"fieldname": "shifa_dhamani_card",
			"fieldtype": "Data",
			"label": "Health Insurance Card No.",
			"insert_after": "shifa_dhamani_beneficiary",
			"depends_on": "shifa_dhamani_beneficiary",
		},
		{
			"fieldname": "shifa_dhamani_category",
			"fieldtype": "Select",
			"label": "Beneficiary Category",
			"options": "\n" + "\n".join(DHAMANI_CATEGORIES),
			"insert_after": "shifa_dhamani_card",
			"depends_on": "shifa_dhamani_beneficiary",
		},
	],
	"Sales Invoice": [
		{
			"fieldname": "shifa_claim_diagnoses",
			"fieldtype": "Data",
			"label": "Diagnoses (ICD-10)",
			"insert_after": "shifa_approval_number",
			"depends_on": "shifa_payer_contract",
			"allow_on_submit": 1,
			"description": "ICD-10 codes of the visit, separated by commas, as the insurer's claim needs them.",
		},
		{
			"fieldname": "shifa_service_date",
			"fieldtype": "Date",
			"label": "Service Date",
			"insert_after": "shifa_claim_diagnoses",
			"depends_on": "shifa_payer_contract",
			"allow_on_submit": 1,
		},
		{
			"fieldname": "shifa_doctor_license",
			"fieldtype": "Data",
			"label": "Doctor Licence No.",
			"insert_after": "shifa_service_date",
			"depends_on": "shifa_payer_contract",
			"allow_on_submit": 1,
		},
		{
			"fieldname": "shifa_eligibility_reference",
			"fieldtype": "Data",
			"label": "Eligibility Reference",
			"insert_after": "shifa_doctor_license",
			"depends_on": "shifa_payer_contract",
			"allow_on_submit": 1,
		},
	],
	"Item": [
		{
			"fieldname": "shifa_hia_service_code",
			"fieldtype": "Data",
			"label": "HIA Service Code",
			"insert_after": "item_group",
			"search_index": 1,
			"description": "The service or medicine code in the Health Insurance Authority's list.",
		},
		{
			"fieldname": "shifa_hia_tariff",
			"fieldtype": "Currency",
			"label": "HIA Tariff",
			"insert_after": "shifa_hia_service_code",
			"description": "The Authority's official price. 0: the hospital's price is claimed.",
		},
	],
	"Healthcare Practitioner": [
		{
			"fieldname": "shifa_license_number",
			"fieldtype": "Data",
			"label": "Medical Licence No.",
			"insert_after": "department",
			"description": "The doctor's licence number (Iraqi Medical Association), printed on insurance claims.",
		},
	],
}


IMAGING_STATUSES = ["Scheduled", "Patient Arrived", "Images Acquired", "Preliminary Report", "Cancelled"]

PACS_FIELDS = {
	"Observation Template": [
		{
			"fieldname": "shifa_imaging_modality",
			"fieldtype": "Link",
			"label": "Imaging Modality",
			"options": "Imaging Modality",
			"insert_after": "observation_category",
			"depends_on": "eval:doc.observation_category=='Imaging'",
			"description": "The device type and AE title the exam's orders go to on the worklist.",
		},
	],
	"Service Request": [
		{
			"fieldname": "shifa_pacs_section",
			"fieldtype": "Section Break",
			"label": "PACS",
			"insert_after": "patient_instructions",
			"collapsible": 1,
			"depends_on": "shifa_accession_number",
		},
		{
			"fieldname": "shifa_accession_number",
			"fieldtype": "Data",
			"label": "Accession Number",
			"insert_after": "shifa_pacs_section",
			"read_only": 1,
			"no_copy": 1,
			"search_index": 1,
			"in_standard_filter": 1,
		},
		{
			"fieldname": "shifa_study_uid",
			"fieldtype": "Data",
			"label": "Study Instance UID",
			"insert_after": "shifa_accession_number",
			"read_only": 1,
			"no_copy": 1,
			"allow_on_submit": 1,
		},
		{
			"fieldname": "shifa_imaging_status",
			"fieldtype": "Select",
			"label": "Imaging Status",
			"options": "\n" + "\n".join(IMAGING_STATUSES),
			"insert_after": "shifa_study_uid",
			"read_only": 1,
			"no_copy": 1,
			"allow_on_submit": 1,
			"in_standard_filter": 1,
		},
		{
			"fieldname": "shifa_pacs_column",
			"fieldtype": "Column Break",
			"insert_after": "shifa_imaging_status",
		},
		{
			"fieldname": "shifa_image_count",
			"fieldtype": "Int",
			"label": "Images",
			"insert_after": "shifa_pacs_column",
			"read_only": 1,
			"no_copy": 1,
			"allow_on_submit": 1,
		},
		{
			"fieldname": "shifa_hl7_status",
			"fieldtype": "Select",
			"label": "HL7 Order",
			"options": "\nSent\nSend Failed",
			"insert_after": "shifa_image_count",
			"read_only": 1,
			"no_copy": 1,
			"allow_on_submit": 1,
		},
		{
			"fieldname": "shifa_hl7_error",
			"fieldtype": "Small Text",
			"label": "HL7 Error",
			"insert_after": "shifa_hl7_status",
			"read_only": 1,
			"no_copy": 1,
			"allow_on_submit": 1,
			"depends_on": "eval:doc.shifa_hl7_status=='Send Failed'",
		},
	],
}

AI_FIELDS = {
	"Patient Encounter": [
		{
			"fieldname": "shifa_ai_section",
			"fieldtype": "Section Break",
			"label": "AI Case Summary",
			"insert_after": "encounter_comment",
			"collapsible": 1,
			"depends_on": "shifa_ai_summary",
		},
		{
			"fieldname": "shifa_ai_summary",
			"fieldtype": "Text Editor",
			"label": "AI Case Summary",
			"insert_after": "shifa_ai_section",
			"read_only": 1,
			"no_copy": 1,
			"allow_on_submit": 1,
			"description": "Suggestions of the AI assistant. They must be reviewed by the treating clinician.",
		},
	],
}

# (name, DICOM modality, AE title), as the Odoo suite seeds them; the exams are matched by their
# abbreviation's prefix.
MODALITIES = [
	("أشعة سينية", "DX", "DX01"),
	("مفراس", "CT", "CT01"),
	("رنين مغناطيسي", "MR", "MR01"),
	("سونار", "US", "US01"),
	("ماموغرام", "MG", "MG01"),
	("أشعة ملونة (تنظير شعاعي)", "RF", "RF01"),
]
EXAM_PREFIX = {
	"XR": "DX",
	"CT": "CT",
	"MRI": "MR",
	"MR": "MR",
	"MRCP": "MR",
	"US": "US",
	"ECHO": "US",
	"MAMMO": "MG",
	"MG": "MG",
	"FL": "RF",
}


def setup_integrations():
	create_custom_fields(DHAMANI_FIELDS, ignore_validate=True, update=True)
	create_custom_fields(AI_FIELDS, ignore_validate=True, update=True)
	if frappe.db.exists("DocType", "Imaging Modality"):
		create_custom_fields(PACS_FIELDS, ignore_validate=True, update=True)
		setup_modalities()
	frappe.clear_cache(doctype="Patient")


def setup_modalities():
	for name, code, ae_title in MODALITIES:
		if not frappe.db.exists("Imaging Modality", {"modality": code}):
			frappe.get_doc(
				{"doctype": "Imaging Modality", "modality_name": name, "modality": code, "ae_title": ae_title}
			).insert(ignore_permissions=True)
	for exam in frappe.get_all(
		"Observation Template",
		filters={"observation_category": "Imaging", "shifa_imaging_modality": ("is", "not set")},
		fields=["name", "abbr"],
	):
		modality = modality_for_abbr(exam.abbr)
		if modality:
			frappe.db.set_value("Observation Template", exam.name, "shifa_imaging_modality", modality, update_modified=False)


def modality_for_abbr(abbr):
	"""The Imaging Modality of an exam by its abbreviation: XR-CHEST is digital X-ray, CT-HEAD CT…"""
	code = EXAM_PREFIX.get((abbr or "").upper().split("-")[0])
	if not code or not frappe.db.table_exists("Imaging Modality"):
		return None
	return frappe.db.get_value("Imaging Modality", {"modality": code, "enabled": 1}, "name")
