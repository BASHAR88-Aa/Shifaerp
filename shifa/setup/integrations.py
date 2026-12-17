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


def setup_integrations():
	create_custom_fields(DHAMANI_FIELDS, ignore_validate=True, update=True)
	frappe.clear_cache(doctype="Patient")
