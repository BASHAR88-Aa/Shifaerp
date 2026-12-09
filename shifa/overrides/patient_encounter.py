"""Imaging orders get their own table on the encounter.

Marley keeps lab tests, imaging and other observations in one "Lab Tests" table, so a doctor
ordered a chest X-ray from a table called lab tests. Shifa adds an "Imaging Orders" table of the
same rows and makes its Service Requests on submit, as Marley does for the lab table."""

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

IMAGING_TABLE = "shifa_imaging_prescription"
IMAGING_CATEGORY = "Imaging"

ENCOUNTER_FIELDS = {
	"Patient Encounter": [
		{
			"fieldname": IMAGING_TABLE,
			"fieldtype": "Table",
			"label": "Imaging Orders",
			"options": "Lab Prescription",
			"insert_after": "lab_test_prescription",
			"allow_on_submit": 0,
		},
	]
}


def setup_encounter_fields():
	if frappe.db.exists("DocType", "Patient Encounter"):
		create_custom_fields(ENCOUNTER_FIELDS, ignore_validate=True)


def validate(doc, method=None):
	set_patient_name(doc)
	split_lab_rows(doc)
	for row in doc.get(IMAGING_TABLE) or []:
		if not row.observation_template:
			frappe.throw(_("Row #{0} (Imaging Orders): choose the imaging exam").format(row.idx))
		row.lab_test_code = None


def split_lab_rows(doc):
	"""One order per row. Marley makes a single Service Request from a lab row, and when the row
	has both a lab test and an "Other Test" it orders only the other test: a CBC with SpO2 in the
	same row never reached the lab. Such a row becomes two, the lab test and the other test."""
	rows = doc.get("lab_test_prescription") or []
	if doc.docstatus != 0 or not any(r.lab_test_code and r.observation_template for r in rows):
		return
	split = []
	for row in rows:
		split.append(row)
		if row.lab_test_code and row.observation_template and not row.service_request:
			other = frappe.copy_doc(row)
			other.lab_test_code = None
			other.lab_test_name = None
			row.observation_template = None
			split.append(other)
	doc.set("lab_test_prescription", [])
	for row in split:
		doc.append("lab_test_prescription", row)


def set_patient_name(doc):
	"""Healthcare fills the patient's name only when the patient field is changed by hand, so an
	encounter opened from an appointment was titled "HLC-PAT-2026-00001 with Dr ..."."""
	if doc.patient and not doc.patient_name:
		doc.patient_name = frappe.db.get_value("Patient", doc.patient, "patient_name")
		doc.set_title()


def on_submit(doc, method=None):
	for row in doc.get(IMAGING_TABLE) or []:
		if row.service_request or not row.observation_template:
			continue
		template = frappe.get_doc("Observation Template", row.observation_template)
		order = doc.get_order_details(template, row)
		order.insert(ignore_permissions=True, ignore_mandatory=True)
		order.submit()
		row.db_set("service_request", order.name, update_modified=False)
