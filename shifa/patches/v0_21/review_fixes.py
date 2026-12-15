"""The second round of fixes from the hospital scenario review."""

import frappe

from shifa.setup.clearance import setup_bed_cleaning, setup_clearance
from shifa.setup.clinical_lists import setup_clinical_lists
from shifa.setup.emergency import setup_er_medicines


def execute():
	frappe.reload_doc("shifa", "doctype", "shifa_settings")
	setup_clearance()
	frappe.db.set_single_value("Shifa Settings", "clearance_before_discharge", 1)
	setup_bed_cleaning()
	frappe.db.set_single_value("Shifa Settings", "bed_cleaning", 1)
	setup_clinical_lists()
	setup_er_medicines()
	_operating_room_bookings()


def _operating_room_bookings():
	"""Bookings made before the fix still carry a consultation fee: bill them as the operation."""
	from shifa.surgery.booking import bill_operation_not_consultation

	for name in frappe.get_all(
		"Patient Appointment",
		filters={"procedure_template": ("is", "set"), "invoiced": 0, "status": ("!=", "Cancelled")},
		pluck="name",
	):
		doc = frappe.get_doc("Patient Appointment", name)
		if frappe.db.exists("Sales Invoice Item", {"reference_dt": "Patient Appointment", "reference_dn": name, "docstatus": 0}):
			continue
		bill_operation_not_consultation(doc)
		frappe.db.set_value(
			"Patient Appointment",
			name,
			{"template_dt": doc.template_dt, "template_dn": doc.template_dn, "invoiced": doc.invoiced},
			update_modified=False,
		)
