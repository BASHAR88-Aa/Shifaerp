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

# Marley's insurance fields: Shifa bills companies through Payer Contracts instead, so these only
# confused staff. They come back if the hospital sets up an Insurance Payor (see setup_form_layout).
INSURANCE_FIELDS = {
	"Patient Appointment": ["insurance_section"],
	"Patient Encounter": ["insurance_section"],
	"Inpatient Record": ["insurance_section"],
	"Sales Invoice": ["total_insurance_coverage_amount"],
	"Sales Invoice Item": ["healthcare_insurance_section"],
}

# The encounter's lab order grid showed only the "Observation" column (where vitals and
# imaging also live) and hid the lab test itself inside the row.
GRID_COLUMNS = {"Lab Prescription": {"lab_test_code": 1}}
GRID_LABELS = {
	"Lab Prescription": {"lab_test_code": "Lab Test", "observation_template": "Other Test"},
	# no label in Healthcare: the timeline read "1 row added to inpatient_occupancies"
	"Inpatient Record": {"inpatient_occupancies": "Bed History"},
}


def setup_form_layout():
	hidden = dict(HIDDEN_FIELDS)
	if not (frappe.db.exists("DocType", "Insurance Payor") and frappe.db.count("Insurance Payor")):
		for doctype, fields in INSURANCE_FIELDS.items():
			hidden[doctype] = [*hidden.get(doctype, []), *fields]
	for doctype, fields in hidden.items():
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
	# Lists titled by the patient link showed the patient's ID ("HLC-PAT-2026-00010").
	for doctype in ("Sample Collection", "Inpatient Record"):
		meta = frappe.get_meta(doctype)
		if meta.title_field == "patient" and meta.has_field("patient_name"):
			make_property_setter(
				doctype, None, "title_field", "patient_name", "Data", for_doctype=True,
				validate_fields_for_doctype=False,
			)
			frappe.clear_cache(doctype=doctype)


# Lists that open as a board: reception works the day's appointments by status, so the sidebar's
# "Patient Appointment" opens the Appointments Board. The plain list stays in the view switcher.
DEFAULT_VIEWS = {"Patient Appointment": "Kanban"}


def setup_default_views():
	for doctype, view in DEFAULT_VIEWS.items():
		if not frappe.db.exists("DocType", doctype) or frappe.get_meta(doctype).default_view == view:
			continue
		make_property_setter(
			doctype, None, "default_view", view, "Select", for_doctype=True, validate_fields_for_doctype=False
		)
		frappe.clear_cache(doctype=doctype)
