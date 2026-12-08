"""Encounters opened from an appointment had no patient name, so their title showed the patient's ID."""

import frappe
from frappe import _


def execute():
	lang = frappe.db.get_single_value("System Settings", "language") or "ar"
	for enc in frappe.get_all(
		"Patient Encounter",
		filters={"patient": ("is", "set")},
		fields=["name", "patient", "patient_name", "title", "practitioner", "practitioner_name"],
	):
		if enc.patient_name and not (enc.title or "").startswith(enc.patient):
			continue
		patient_name = enc.patient_name or frappe.db.get_value("Patient", enc.patient, "patient_name")
		if not patient_name:
			continue
		title = _("{0} with {1}", lang=lang).format(patient_name, enc.practitioner_name or enc.practitioner)[:100]
		frappe.db.set_value(
			"Patient Encounter", enc.name, {"patient_name": patient_name, "title": title}, update_modified=False
		)
