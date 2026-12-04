"""Ward and room types an Iraqi private hospital starts with, billed per day."""

import frappe

# (service unit type, item code, kind). Rates start at 0: each hospital sets its own prices.
UNIT_TYPES = [
	("ردهة عامة", "أجور ردهة عامة / يوم", "bed"),
	("غرفة خاصة", "أجور غرفة خاصة / يوم", "bed"),
	("جناح VIP", "أجور جناح VIP / يوم", "bed"),
	("عناية مركزة", "أجور عناية مركزة / يوم", "bed"),
	("صالة عمليات", "أجور صالة عمليات", "theatre"),
]


def setup_inpatient():
	"""Idempotent. Needs the item groups and UOMs the ERPNext setup wizard creates."""
	# A new Check on a Single has no stored value on existing sites; store its default.
	if not frappe.db.exists("Singles", {"doctype": "Shifa Settings", "field": "round_up_bed_days"}):
		frappe.db.set_single_value("Shifa Settings", "round_up_bed_days", 1)

	if not frappe.db.exists("Item Group", "Services"):
		return
	uom = "Day" if frappe.db.exists("UOM", "Day") else ("Nos" if frappe.db.exists("UOM", "Nos") else None)
	if not uom:
		return

	for unit_type, item_code, kind in UNIT_TYPES:
		if frappe.db.exists("Healthcare Service Unit Type", unit_type):
			continue
		doc = frappe.new_doc("Healthcare Service Unit Type")
		doc.service_unit_type = unit_type
		doc.is_billable = 1
		doc.item_code = item_code
		doc.item_group = "Services"
		doc.uom = uom
		doc.rate = 0
		if kind == "bed":
			doc.inpatient_occupancy = 1
			# A started day is billed as a full day, the norm in Iraqi hospitals.
			doc.no_of_hours = 24
			doc.minimum_billable_qty = 1
		else:
			doc.allow_appointments = 1
			if doc.meta.has_field("is_ot"):
				doc.is_ot = 1
		doc.insert(ignore_permissions=True)
		if not doc.item:
			# Marley only auto-creates the billing item for bed types.
			doc.create_service_unit_item()
