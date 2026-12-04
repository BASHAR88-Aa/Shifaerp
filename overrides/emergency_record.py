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
