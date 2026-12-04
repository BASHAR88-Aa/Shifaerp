"""Shorter forms at the reception desk: sections staff rarely fill fold away, as in Odoo's notebook.

They stay one click away, and a folded section opens by itself while it misses a required value."""

import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

FOLDED_SECTIONS = {
	"Patient Appointment": ["insurance_section", "source_section", "appointment_notes_section"],
	"Patient": ["sb_relation", "personal_and_social_history", "risk_factors", "more_info"],
}


def setup_form_layout():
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
