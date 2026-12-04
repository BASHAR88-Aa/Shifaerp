import frappe

from shifa.overrides.patient import next_file_number
from shifa.setup.patient_fields import setup_patient_fields


def execute():
	"""Give every existing patient a file number for the wristband barcode, oldest first."""
	setup_patient_fields()
	frappe.clear_cache(doctype="Patient")
	for name in frappe.get_all(
		"Patient", filters={"shifa_file_number": ("is", "not set")}, pluck="name", order_by="creation asc"
	):
		frappe.db.set_value("Patient", name, "shifa_file_number", next_file_number(), update_modified=False)
