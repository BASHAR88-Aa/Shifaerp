"""A bed a patient leaves is cleaned before the next patient: it shows "Cleaning" until a nurse
or housekeeping marks it ready, and admission does not offer it meanwhile. Healthcare freed the
bed the moment the patient left."""

import frappe
from frappe import _

CLEANING = "Cleaning"
VACANT = "Vacant"
STAFF_ROLES = {"Nursing User", "Physician", "Healthcare Administrator", "System Manager"}


def is_on():
	return bool(frappe.db.get_single_value("Shifa Settings", "bed_cleaning"))


def beds_left(doc, table):
	"""The beds the patient left in this save."""
	before = doc.get_doc_before_save()
	was_left = {row.name for row in before.get(table) if row.left} if before else set()
	return {row.service_unit for row in doc.get(table) if row.left and row.name not in was_left and row.service_unit}


def mark_left_beds(doc, method=None):
	"""Inpatient Record / Emergency Record on_update."""
	if not is_on():
		return
	table = "inpatient_occupancies" if doc.doctype == "Inpatient Record" else "occupancies"
	for bed in beds_left(doc, table):
		# a bed someone already moved into is not held for cleaning
		if frappe.db.get_value("Healthcare Service Unit", bed, "occupancy_status") == VACANT:
			frappe.db.set_value("Healthcare Service Unit", bed, "occupancy_status", CLEANING)


@frappe.whitelist()
def mark_bed_clean(service_unit: str) -> None:
	if not STAFF_ROLES & set(frappe.get_roles()):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	if frappe.db.get_value("Healthcare Service Unit", service_unit, "occupancy_status") != CLEANING:
		frappe.throw(_("This bed is not waiting for cleaning"))
	frappe.db.set_value("Healthcare Service Unit", service_unit, "occupancy_status", VACANT)
