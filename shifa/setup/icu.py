"""Intensive care: the "Intensive Care" mark on bed types (the ICU type from the inpatient setup is
marked), and the ventilator day item billed for each day on mechanical ventilation."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from shifa.inpatient.icu import ICU_FIELD
from shifa.setup.inpatient import UNIT_TYPES

ICU_UNIT_TYPE = UNIT_TYPES[3][0]  # عناية مركزة
VENTILATOR_ITEM = "أجور جهاز التنفس الاصطناعي / يوم"

ICU_FIELDS = {
	"Healthcare Service Unit Type": [
		{
			"fieldname": ICU_FIELD,
			"fieldtype": "Check",
			"label": "Intensive Care",
			"insert_after": "inpatient_occupancy",
			"depends_on": "inpatient_occupancy",
			"description": "Beds of this type are on the ICU Board and keep an ICU flowsheet (ICU, CCU, NICU...)",
		},
	],
}


def setup_icu():
	"""Idempotent. The item needs the item groups and UOMs the ERPNext setup wizard creates."""
	if not frappe.db.exists("DocType", "Healthcare Service Unit Type"):
		return
	create_custom_fields(ICU_FIELDS, ignore_validate=True, update=True)
	if frappe.db.exists("Healthcare Service Unit Type", ICU_UNIT_TYPE):
		frappe.db.set_value("Healthcare Service Unit Type", ICU_UNIT_TYPE, ICU_FIELD, 1, update_modified=False)
	setup_ventilator_item()


def setup_ventilator_item():
	if not frappe.db.exists("Item Group", "Services"):
		return
	if not frappe.db.exists("Item", VENTILATOR_ITEM):
		uom = "Day" if frappe.db.exists("UOM", "Day") else ("Nos" if frappe.db.exists("UOM", "Nos") else None)
		if not uom:
			return
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": VENTILATOR_ITEM,
				"item_name": VENTILATOR_ITEM,
				"item_group": "Services",
				"stock_uom": uom,
				"is_stock_item": 0,
				"is_sales_item": 1,
			}
		).insert(ignore_permissions=True)
	if not frappe.db.get_single_value("Shifa Settings", "ventilator_item"):
		frappe.db.set_single_value("Shifa Settings", "ventilator_item", VENTILATOR_ITEM)
