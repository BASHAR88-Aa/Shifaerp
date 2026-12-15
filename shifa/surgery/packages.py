"""Surgery packages: one agreed price for an operation and what goes with it.

A private hospital in Iraq sells an operation as a package: the operation, the operating room,
the anaesthetist, the consumables, the surgeon's ward visits and a few days in a room for one
price agreed before admission. The patient's package (Patient Package) is linked to the
admission, and when the cashier bills the admission:

- the package is one line at the agreed price;
- what it includes stays on the invoice at no charge ("in the package"), so every service is
  still marked billed and the patient sees what they got;
- days in the room beyond the days included, and anything else the package does not include
  (medicines, lab tests, scans), are billed as usual."""

import frappe
from frappe import _
from frappe.utils import cint, flt

FREE = 100  # discount percentage of a line the package includes


def active_packages(patient):
	return frappe.get_all(
		"Patient Package",
		filters={"patient": patient, "inpatient_record": ("is", "set"), "invoiced": 0, "status": ("!=", "Cancelled")},
		fields=["name", "surgery_package", "price", "inpatient_record"],
	)


def apply_packages(patient, services):
	"""Rows of get_healthcare_services_to_invoice, with each active package's line added and what
	it includes made free."""
	for patient_package in active_packages(patient):
		package = frappe.get_cached_doc("Surgery Package", patient_package.surgery_package)
		admission = patient_package.inpatient_record
		note = _("Included in the package {0}").format(package.package_name)
		days_left = cint(package.included_days)

		for row in services:
			if row.get("discount_percentage") == FREE:
				continue
			if days_left and _is_rent_of(row, admission, package.ward_type):
				qty = flt(row.get("qty")) or 1
				free_days = min(days_left, qty)
				days_left -= free_days
				row["discount_percentage"] = round(free_days / qty * 100, 6)
				row["description"] = note if free_days == qty else _("{0} of {1} days included in the package {2}").format(
					free_days, qty, package.package_name
				)
			elif _is_included(row, admission, package):
				row["discount_percentage"] = FREE
				row["description"] = note

		services.append(
			{
				"service": package.item,
				"reference_type": "Patient Package",
				"reference_name": patient_package.name,
				"qty": 1,
				"rate": flt(patient_package.price),
				"description": package.package_name,
			}
		)
	return services


def _admission_of(row):
	reference_type, name = row.get("reference_type"), row.get("reference_name")
	if reference_type == "Inpatient Occupancy":
		return frappe.db.get_value("Inpatient Occupancy", name, "parent")
	if reference_type == "Inpatient Record Item":
		return frappe.db.get_value("Inpatient Record Item", name, "parent")
	if reference_type in ("Patient Encounter", "Service Request", "Clinical Procedure"):
		return frappe.db.get_value(reference_type, name, "inpatient_record")
	if reference_type == "Surgery Charge":
		procedure = frappe.db.get_value("Surgery Charge", name, "parent")
		return frappe.db.get_value("Clinical Procedure", procedure, "inpatient_record")
	return None


def _is_rent_of(row, admission, ward_type):
	reference_type, name = row.get("reference_type"), row.get("reference_name")
	if reference_type == "Inpatient Occupancy":
		occupancy = name
	elif reference_type == "Inpatient Record Item":
		occupancy = frappe.db.get_value("Inpatient Record Item", name, "inpatient_occupancy")
	else:
		return False
	if not occupancy or _admission_of(row) != admission:
		return False
	if not ward_type:
		return True
	bed = frappe.db.get_value("Inpatient Occupancy", occupancy, "service_unit")
	return frappe.db.get_value("Healthcare Service Unit", bed, "service_unit_type") == ward_type


def _is_included(row, admission, package):
	reference_type, name = row.get("reference_type"), row.get("reference_name")
	if reference_type == "Surgery Charge":
		if _admission_of(row) != admission:
			return False
		charge_type = frappe.db.get_value("Surgery Charge", name, "charge_type")
		return bool(
			(charge_type == "Operating Room" and package.includes_operating_room)
			or (charge_type == "Anaesthesia" and package.includes_anaesthesia)
			or (charge_type == "Consumable" and package.includes_consumables)
		)
	if reference_type == "Service Request":
		template_dt, template_dn = frappe.db.get_value("Service Request", name, ["template_dt", "template_dn"])
		return (
			template_dt == "Clinical Procedure Template"
			and template_dn == package.procedure_template
			and _admission_of(row) in (admission, None)
		)
	if reference_type == "Clinical Procedure":
		return (
			frappe.db.get_value("Clinical Procedure", name, "procedure_template") == package.procedure_template
			and _admission_of(row) in (admission, None)
		)
	if reference_type == "Patient Encounter":
		return bool(package.includes_doctor_visits) and _admission_of(row) == admission
	return False


def update_package_status(invoice, method=None):
	"""Sales Invoice on_submit / on_cancel: the package is billed, or open again."""
	for item in invoice.items:
		if item.reference_dt == "Patient Package" and item.reference_dn:
			doc = frappe.get_doc("Patient Package", item.reference_dn)
			if doc.status != "Cancelled":
				doc.db_set("status", "Billed" if method == "on_submit" else ("Active" if doc.inpatient_record else "Quoted"))
