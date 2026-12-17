"""Fields Iraqi hospitals need on every patient file."""

from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

IRAQ_GOVERNORATES = [
	"بغداد",
	"البصرة",
	"نينوى",
	"أربيل",
	"السليمانية",
	"دهوك",
	"حلبجة",
	"كركوك",
	"الأنبار",
	"بابل",
	"كربلاء",
	"النجف",
	"القادسية",
	"المثنى",
	"ذي قار",
	"ميسان",
	"واسط",
	"صلاح الدين",
	"ديالى",
]

PATIENT_FIELDS = {
	"Patient": [
		{
			# The patient's number on the wristband barcode. Patient IDs can be the patient's
			# Arabic name, which a barcode cannot carry, so every patient also gets a number.
			"fieldname": "shifa_file_number",
			"fieldtype": "Data",
			"label": "File Number",
			"insert_after": "patient_name",
			"read_only": 1,
			"unique": 1,
			"no_copy": 1,
			"in_list_view": 1,
			"in_standard_filter": 1,
			"bold": 1,
		},
		{
			"fieldname": "shifa_iraq_section",
			"fieldtype": "Section Break",
			"label": "Iraqi Identity",
			"insert_after": "image",
		},
		{
			"fieldname": "shifa_national_id",
			"fieldtype": "Data",
			"label": "National ID Number",
			"description": "12-digit Iraqi unified national card number",
			"insert_after": "shifa_iraq_section",
			"in_standard_filter": 1,
			"search_index": 1,
		},
		{
			"fieldname": "shifa_mother_name",
			"fieldtype": "Data",
			"label": "Mother's Name",
			"insert_after": "shifa_national_id",
		},
		{
			"fieldname": "shifa_iraq_column",
			"fieldtype": "Column Break",
			"insert_after": "shifa_mother_name",
		},
		{
			"fieldname": "shifa_governorate",
			"fieldtype": "Select",
			"label": "Governorate",
			"options": "\n" + "\n".join(IRAQ_GOVERNORATES),
			"insert_after": "shifa_iraq_column",
			"in_standard_filter": 1,
		},
		{
			"fieldname": "shifa_district",
			"fieldtype": "Data",
			"label": "District / Area",
			"insert_after": "shifa_governorate",
		},
		{
			"fieldname": "shifa_payer_contract",
			"fieldtype": "Link",
			"label": "Payer Contract",
			"options": "Payer Contract",
			"description": "Company or insurer that covers this patient. Leave empty for cash patients.",
			"insert_after": "shifa_district",
		},
		{
			"fieldname": "shifa_member_id",
			"fieldtype": "Data",
			"label": "Member ID",
			"depends_on": "shifa_payer_contract",
			"insert_after": "shifa_payer_contract",
		},
		# Arabic-normalised names for the duplicate check (shifa.reception.duplicates)
		{
			"fieldname": "shifa_name_key",
			"fieldtype": "Data",
			"label": "Name Key",
			"insert_after": "shifa_member_id",
			"hidden": 1,
			"read_only": 1,
			"no_copy": 1,
			"search_index": 1,
		},
		{
			"fieldname": "shifa_mother_key",
			"fieldtype": "Data",
			"label": "Mother Name Key",
			"insert_after": "shifa_name_key",
			"hidden": 1,
			"read_only": 1,
			"no_copy": 1,
			"search_index": 1,
		},
	],
	"Sales Invoice": [
		{
			"fieldname": "shifa_payer_contract",
			"fieldtype": "Link",
			"label": "Payer Contract",
			"options": "Payer Contract",
			"insert_after": "customer_name",
			"read_only": 1,
			"in_standard_filter": 1,
		},
		{
			"fieldname": "shifa_contract_role",
			"fieldtype": "Select",
			"label": "Contract Role",
			"options": "\nPatient Share\nContract Share",
			"insert_after": "shifa_payer_contract",
			"read_only": 1,
			"depends_on": "shifa_payer_contract",
		},
		{
			"fieldname": "shifa_contract_pair",
			"fieldtype": "Link",
			"label": "Paired Invoice",
			"options": "Sales Invoice",
			"insert_after": "shifa_contract_role",
			"read_only": 1,
			"depends_on": "shifa_payer_contract",
			"no_copy": 1,
		},
		{
			"fieldname": "shifa_approval_number",
			"fieldtype": "Data",
			"label": "Approval Number",
			"insert_after": "shifa_contract_pair",
			"depends_on": "patient",
			"allow_on_submit": 1,
			"description": "The contracted company's pre-approval number, for services that need it",
		},
	],
	"Sales Invoice Item": [
		{
			"fieldname": "shifa_surcharge_percentage",
			"fieldtype": "Percent",
			"label": "Night / Friday Surcharge %",
			"insert_after": "rate",
			"read_only": 1,
			"description": "Added to the visit fee because the visit was at night or on a Friday (Shifa Settings)",
			"depends_on": "shifa_surcharge_percentage",
		},
	],
	"Payment Entry": [
		{
			"fieldname": "shifa_inpatient_record",
			"fieldtype": "Link",
			"label": "Inpatient Record",
			"options": "Inpatient Record",
			"insert_after": "party_name",
			"read_only": 1,
			"search_index": 1,
			"description": "Set when this payment is an admission deposit",
		},
	],
}


def setup_patient_fields():
	create_custom_fields(PATIENT_FIELDS, ignore_validate=True, update=True)
