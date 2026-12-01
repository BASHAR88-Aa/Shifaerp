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
