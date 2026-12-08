"""Emergency Records are titled by the patient's name, which Healthcare left empty."""

import frappe


def execute():
	for record, patient in frappe.get_all(
		"Emergency Record", filters={"patient": ("is", "set")}, fields=["name", "patient"], as_list=True
	):
		name = frappe.db.get_value("Patient", patient, "patient_name")
		if name:
			frappe.db.set_value("Emergency Record", record, "patient_name", name, update_modified=False)
