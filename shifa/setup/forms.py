"""Shorter forms at the reception desk: sections staff rarely fill fold away, as in Odoo's notebook.

They stay one click away, and a folded section opens by itself while it misses a required value."""

import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

FOLDED_SECTIONS = {
	"Patient Appointment": ["insurance_section", "source_section", "appointment_notes_section"],
	"Patient": ["sb_relation", "personal_and_social_history", "risk_factors", "more_info"],
}


# Fields only an administrator needs: one company and one numbering per hospital.
HIDDEN_FIELDS = {
	"Patient Appointment": ["naming_series", "company"],
	"Patient Encounter": ["naming_series", "company"],
	"Lab Test": ["company"],
}

# The encounter's lab order grid showed only the "Observation" column (where vitals and
# imaging also live) and hid the lab test itself inside the row.
GRID_COLUMNS = {"Lab Prescription": {"lab_test_code": 1}}
GRID_LABELS = {"Lab Prescription": {"lab_test_code": "Lab Test", "observation_template": "Imaging / Other Test"}}


def setup_form_layout():
	for doctype, fields in HIDDEN_FIELDS.items():
		meta = frappe.get_meta(doctype) if frappe.db.exists("DocType", doctype) else None
		for fieldname in fields:
			df = meta and meta.get_field(fieldname)
			# a required field with no default would block saving if hidden
			if df and not df.hidden and (not df.reqd or df.default or fieldname == "company"):
				make_property_setter(doctype, fieldname, "hidden", 1, "Check", validate_fields_for_doctype=False)
	for doctype, fields in GRID_COLUMNS.items():
		meta = frappe.get_meta(doctype) if frappe.db.exists("DocType", doctype) else None
		for fieldname, shown in fields.items():
			if meta and meta.get_field(fieldname) and meta.get_field(fieldname).in_list_view != shown:
				make_property_setter(
					doctype, fieldname, "in_list_view", shown, "Check", validate_fields_for_doctype=False
				)
	for doctype, labels in GRID_LABELS.items():
		meta = frappe.get_meta(doctype) if frappe.db.exists("DocType", doctype) else None
		for fieldname, label in labels.items():
			if meta and meta.get_field(fieldname) and meta.get_field(fieldname).label != label:
				make_property_setter(doctype, fieldname, "label", label, "Data", validate_fields_for_doctype=False)
	for doctype, sections in FOLDED_SECTIONS.items():
		if not frappe.db.exists("DocType", doctype):
			continue
		meta = frappe.get_meta(doctype)
		for fieldname in sections:
			df = meta.get_field(fieldname)
			if not df or df.fieldtype != "Section Break" or df.collapsible:
				continue
			make_property_setter(
				doctype, fieldname, "collapsible", 1, "Check", validate_fields_for_doctype=False
			)


def setup_patient_links():
	"""Patients are picked and shown by their current name, not by the record's ID.

	Marley names a patient record after the patient by default, so fixing a typo in the name left
	the old spelling as the ID that every link showed. New patients get a numbered ID instead, and
	links show the patient's name with the ID under it; the file number is searchable too."""
	if not frappe.db.exists("DocType", "Patient"):
		return
	if frappe.db.exists("DocType", "Healthcare Settings"):
		frappe.db.set_single_value("Healthcare Settings", "patient_name_by", "Naming Series")
	make_property_setter(
		"Patient", None, "show_title_field_in_link", 1, "Check", for_doctype=True,
		validate_fields_for_doctype=False,
	)
	meta = frappe.get_meta("Patient")
	search = [f.strip() for f in (meta.search_fields or "").split(",") if f.strip()]
	if meta.has_field("shifa_file_number") and "shifa_file_number" not in search:
		make_property_setter(
			"Patient", None, "search_fields", ",".join(["shifa_file_number", *search]), "Data",
			for_doctype=True, validate_fields_for_doctype=False,
		)
	frappe.clear_cache(doctype="Patient")
