"""Medicines given in the emergency room: they leave the emergency store, not the pharmacy, and
the nurse records each one as given, with who gave it and when. Before, an injection ordered in
the ED was dispensed from the pharmacy's shelf and nothing said whether the patient received it."""

import frappe
from frappe import _
from frappe.utils import now_datetime

from shifa.setup.stores import hospital_stores, pharmacy_warehouse

ER_STORE = "مخزن الطوارئ"
GIVING_ROLES = {"Nursing User", "Physician", "Healthcare Administrator", "System Manager"}


def er_warehouse(company):
	abbr = frappe.get_cached_value("Company", company, "abbr") if company else None
	name = f"{ER_STORE} - {abbr}" if abbr else None
	return name if name and frappe.db.exists("Warehouse", name) else None


def emergency_record_of(reference_dt, reference_dn):
	"""The emergency visit a prescription line was ordered in, if any."""
	if not reference_dn:
		return None
	if reference_dt == "Medication Request":
		record, encounter = frappe.db.get_value("Medication Request", reference_dn, ["emergency_record", "order_group"]) or (
			None,
			None,
		)
		if record:
			return record
	elif reference_dt == "Drug Prescription":
		encounter = frappe.db.get_value("Drug Prescription", reference_dn, "parent")
	else:
		return None
	return frappe.db.get_value("Patient Encounter", encounter, "emergency_record") if encounter else None


def use_emergency_store(doc, lines):
	"""Sales Invoice: the prescription lines of an emergency visit leave the emergency store."""
	store = er_warehouse(doc.company)
	if not store:
		return
	stores = hospital_stores(doc.company)
	pharmacy = pharmacy_warehouse(doc.company)
	moved = []
	for item in lines:
		if not emergency_record_of(item.get("reference_dt"), item.get("reference_dn")):
			continue
		# another department's store picked on purpose is kept
		if item.warehouse not in stores or item.warehouse == pharmacy:
			item.warehouse = store
		moved.append(item)
	if moved and len(moved) == len(lines):
		doc.set_warehouse = store


def requests_of(emergency_record):
	encounters = frappe.get_all("Patient Encounter", filters={"emergency_record": emergency_record, "docstatus": 1}, pluck="name")
	or_filters = {"emergency_record": emergency_record}
	if encounters:
		or_filters["order_group"] = ("in", encounters)
	return frappe.get_all(
		"Medication Request",
		filters={"docstatus": 1},
		or_filters=or_filters,
		fields=[
			"name", "medication", "medication_item", "dosage", "dosage_form", "quantity", "order_date", "order_time",
			"practitioner_name", "billing_status", "shifa_given_by", "shifa_given_at",
		],
		order_by="creation asc",
	)


@frappe.whitelist()
def get_medicines(emergency_record: str) -> list[dict]:
	frappe.has_permission("Emergency Record", "read", emergency_record, throw=True)
	rows = requests_of(emergency_record)
	for row in rows:
		row.item_name = frappe.db.get_value("Item", row.medication_item, "item_name") if row.medication_item else row.medication
		row.given_by_name = frappe.utils.get_fullname(row.shifa_given_by) if row.shifa_given_by else None
	return rows


@frappe.whitelist()
def mark_given(medication_request: str) -> dict:
	if not GIVING_ROLES & set(frappe.get_roles()):
		frappe.throw(_("Only a nurse or a doctor records a medicine as given"), frappe.PermissionError)
	request = frappe.db.get_value(
		"Medication Request", medication_request, ["docstatus", "shifa_given_at"], as_dict=True
	)
	if not request or request.docstatus != 1:
		frappe.throw(_("This medicine order is not active"))
	if request.shifa_given_at:
		frappe.throw(_("Already recorded as given"))
	values = {"shifa_given_by": frappe.session.user, "shifa_given_at": now_datetime()}
	frappe.db.set_value("Medication Request", medication_request, values)
	return values
