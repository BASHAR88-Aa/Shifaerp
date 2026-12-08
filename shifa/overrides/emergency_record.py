"""Bill the hospital's ED fee on an Emergency Record instead of the doctor's clinic fee."""

import frappe
from frappe.utils import flt


def before_validate(doc, method=None):
	item = frappe.db.get_single_value("Shifa Settings", "emergency_item")
	if not item or doc.get("consultation_item"):
		return
	doc.consultation_item = item
	if not flt(doc.get("consultation_charge")):
		doc.consultation_charge = _selling_rate(item)


def _selling_rate(item):
	price_list = frappe.db.get_single_value("Selling Settings", "selling_price_list") or "Standard Selling"
	return flt(frappe.db.get_value("Item Price", {"item_code": item, "price_list": price_list, "selling": 1}, "price_list_rate"))


def validate(doc, method=None):
	"""The record is titled by the patient's name; Healthcare leaves it empty, so the ED board and
	the form showed only HLC-ED-2026-00001."""
	if doc.patient:
		doc.patient_name = frappe.db.get_value("Patient", doc.patient, "patient_name")


def patient_renamed(patient, method=None, old=None, new=None, merge=False):
	"""Patient.after_rename: "Identify Patient" merges the unidentified file into the real one."""
	name = frappe.db.get_value("Patient", new, "patient_name")
	for record in frappe.get_all("Emergency Record", filters={"patient": new}, pluck="name"):
		frappe.db.set_value("Emergency Record", record, "patient_name", name, update_modified=False)
