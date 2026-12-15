"""Emergency department defaults on top of Marley's Emergency Record: an ED fee item and an ED ward."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

EMERGENCY_ITEM = "كشفية طوارئ"
ED_BED_TYPE = "سرير طوارئ"
ED_BED_ITEM = "أجور سرير طوارئ"
ED_WARD = "ردهة الطوارئ"
ED_BEDS = 6


def setup_emergency():
	"""Idempotent. Needs the item groups and UOMs the ERPNext setup wizard creates."""
	if not frappe.db.exists("Item Group", "Services"):
		return
	if not frappe.db.exists("Item", EMERGENCY_ITEM):
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": EMERGENCY_ITEM,
				"item_name": EMERGENCY_ITEM,
				"item_group": "Services",
				"stock_uom": "Nos" if frappe.db.exists("UOM", "Nos") else frappe.db.get_single_value("Stock Settings", "stock_uom"),
				"is_stock_item": 0,
				"is_sales_item": 1,
			}
		).insert(ignore_permissions=True)
	if not frappe.db.get_single_value("Shifa Settings", "emergency_item"):
		frappe.db.set_single_value("Shifa Settings", "emergency_item", EMERGENCY_ITEM)

	_ensure_bed_type()
	for company in frappe.get_all("Company", pluck="name"):
		_ensure_ward(company)
	setup_er_medicines()


# Medicines given in the ED, each recorded as given by the nurse (shifa.emergency_room.medicines).
MEDICINE_FIELDS = {
	"Medication Request": [
		{"fieldname": "shifa_given_by", "fieldtype": "Link", "label": "Given By", "options": "User", "read_only": 1, "insert_after": "qty_invoiced"},
		{"fieldname": "shifa_given_at", "fieldtype": "Datetime", "label": "Given At", "read_only": 1, "insert_after": "shifa_given_by"},
	],
	"Emergency Record": [
		{"fieldname": "shifa_medicines_section", "fieldtype": "Section Break", "label": "Medicines Given", "insert_after": "nursing_snapshot"},
		{"fieldname": "shifa_medicines_html", "fieldtype": "HTML", "label": "Medicines", "insert_after": "shifa_medicines_section"},
	],
}


def setup_er_medicines():
	"""Idempotent."""
	if frappe.db.exists("DocType", "Emergency Record"):
		create_custom_fields(MEDICINE_FIELDS, ignore_validate=True)


def _ensure_bed_type():
	if frappe.db.exists("Healthcare Service Unit Type", ED_BED_TYPE):
		return
	uom = "Day" if frappe.db.exists("UOM", "Day") else "Nos"
	doc = frappe.new_doc("Healthcare Service Unit Type")
	doc.update(
		{
			"service_unit_type": ED_BED_TYPE,
			"is_billable": 1,
			"item_code": ED_BED_ITEM,
			"item_group": "Services",
			"uom": uom,
			"rate": 0,
			"inpatient_occupancy": 1,
			"no_of_hours": 24,
			"minimum_billable_qty": 1,
		}
	)
	doc.insert(ignore_permissions=True)


def _ensure_ward(company):
	from shifa.inpatient.ward import create_ward

	if frappe.db.exists("Healthcare Service Unit", {"healthcare_service_unit_name": ED_WARD, "company": company}):
		return
	create_ward(ED_WARD, ED_BED_TYPE, ED_BEDS, company)
