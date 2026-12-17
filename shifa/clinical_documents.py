"""What consent forms and medical certificates share: filling the patient, doctor and company from
the visit they are made from, and refusing a visit of another patient."""

import frappe
from frappe import _

# link field -> (doctype, its patient field, its doctor field)
RELATED = {
	"patient_encounter": ("Patient Encounter", "patient", "practitioner"),
	"inpatient_record": ("Inpatient Record", "patient", "primary_practitioner"),
	"emergency_record": ("Emergency Record", "patient", "attending_practitioner"),
	"clinical_procedure": ("Clinical Procedure", "patient", "practitioner"),
}


def fill_from_related(doc):
	"""Patient and doctor from the encounter, admission, emergency visit or operation the document
	belongs to; each of them must be this patient's."""
	for fieldname, (doctype, patient_field, doctor_field) in RELATED.items():
		name = doc.get(fieldname) if doc.meta.has_field(fieldname) else None
		if not name:
			continue
		meta = frappe.get_meta(doctype)
		fields = [patient_field] + ([doctor_field] if meta.has_field(doctor_field) else [])
		values = frappe.db.get_value(doctype, name, fields, as_dict=True)
		if not values:
			continue
		if not doc.patient:
			doc.patient = values.get(patient_field)
		elif values.get(patient_field) and values.get(patient_field) != doc.patient:
			frappe.throw(_("{0} {1} belongs to another patient").format(_(doctype), name))
		if not doc.practitioner and values.get(doctor_field):
			doc.practitioner = values.get(doctor_field)
	if doc.practitioner and doc.meta.has_field("practitioner_name") and not doc.practitioner_name:
		doc.practitioner_name = frappe.db.get_value("Healthcare Practitioner", doc.practitioner, "practitioner_name")
	if doc.patient and not doc.patient_name:
		doc.patient_name = frappe.db.get_value("Patient", doc.patient, "patient_name")
	if not doc.company:
		doc.company = (
			frappe.defaults.get_user_default("Company")
			or frappe.db.get_single_value("Global Defaults", "default_company")
			or frappe.db.get_value("Company", {}, "name")
		)


def patient_age(patient, on=None):
	from shifa.barcode import age_text

	dob = frappe.db.get_value("Patient", patient, "dob") if patient else None
	return age_text(dob, on) if dob else ""
