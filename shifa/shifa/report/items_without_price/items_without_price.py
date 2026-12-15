"""Services and medicines the hospital sells that have no price in the selling price list, so the
cashier's bill shows them at zero. Each row says what uses the item (a lab test, an operation, a
ward bed...) and how many times it was billed at zero lately."""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, today

# what a service item is the price of; Healthcare bills the item of each
SERVICE_TEMPLATES = (
	("Lab Test Template", "lab_test_code", "Lab Test"),
	("Observation Template", "item", "Scan / Observation"),
	("Clinical Procedure Template", "item", "Operation / Procedure"),
	("Healthcare Service Unit Type", "item", "Bed / Room"),
	("Appointment Type Service Item", "op_consulting_charge_item", "Consultation"),
	("Healthcare Practitioner", "op_consulting_charge_item", "Consultation"),
)
# priced on their own record, not in the price list
PRICED_ELSEWHERE = (("Surgery Package", "item"),)
RECENT_DAYS = 30


def execute(filters=None):
	filters = frappe._dict(filters or {})
	price_list = filters.price_list or default_price_list()
	rows = get_data(price_list, filters)
	return get_columns(), rows, None, None, get_summary(rows)


def default_price_list():
	return frappe.db.get_single_value("Selling Settings", "selling_price_list") or "Standard Selling"


def get_columns():
	return [
		{"fieldname": "item_code", "label": _("Item"), "fieldtype": "Link", "options": "Item", "width": 170},
		{"fieldname": "item_name", "label": _("Item Name"), "fieldtype": "Data", "width": 220},
		{"fieldname": "item_group", "label": _("Item Group"), "fieldtype": "Link", "options": "Item Group", "width": 130},
		{"fieldname": "used_for", "label": _("Used For"), "fieldtype": "Data", "width": 160},
		{"fieldname": "billed_at_zero", "label": _("Billed at Zero (30 days)"), "fieldtype": "Int", "width": 150},
	]


def items_with_price(price_list):
	return set(
		frappe.get_all(
			"Item Price",
			filters={"price_list": price_list, "selling": 1, "price_list_rate": (">", 0)},
			pluck="item_code",
		)
	)


def used_for():
	uses = {}
	for doctype, field, label in SERVICE_TEMPLATES:
		if not frappe.db.exists("DocType", doctype) or not frappe.get_meta(doctype).has_field(field):
			continue
		for item in frappe.get_all(doctype, filters={field: ("is", "set")}, pluck=field, distinct=True):
			uses.setdefault(item, label)
	return uses


def billed_at_zero():
	sii = frappe.qb.DocType("Sales Invoice Item")
	si = frappe.qb.DocType("Sales Invoice")
	rows = (
		frappe.qb.from_(sii)
		.join(si)
		.on(sii.parent == si.name)
		.select(sii.item_code, frappe.query_builder.functions.Count("*"))
		.where(
			(si.docstatus == 1)
			& (si.posting_date >= add_days(today(), -RECENT_DAYS))
			& (sii.rate == 0)
			& (sii.price_list_rate == 0)
			& (sii.is_free_item == 0)
		)
		.groupby(sii.item_code)
		.run()
	)
	return dict(rows)


def get_data(price_list, filters):
	priced = items_with_price(price_list)
	for doctype, field in PRICED_ELSEWHERE:
		if frappe.db.exists("DocType", doctype):
			priced.update(frappe.get_all(doctype, filters={field: ("is", "set")}, pluck=field))
	uses = used_for()
	zero = billed_at_zero()
	item_filters = {"disabled": 0, "is_sales_item": 1, "has_variants": 0}
	if filters.get("item_group"):
		item_filters["item_group"] = filters.item_group
	rows = []
	for item in frappe.get_all("Item", filters=item_filters, fields=["name", "item_name", "item_group", "is_stock_item"]):
		if item.name in priced:
			continue
		# a stock item nobody sells (a consumable of the stores) is not a missing price
		if item.is_stock_item and item.name not in zero and item.name not in uses and not filters.get("all_items"):
			continue
		rows.append(
			{
				"item_code": item.name,
				"item_name": item.item_name,
				"item_group": item.item_group,
				"used_for": _(uses[item.name]) if item.name in uses else "",
				"billed_at_zero": cint(zero.get(item.name)),
			}
		)
	rows.sort(key=lambda row: (-row["billed_at_zero"], not row["used_for"], row["item_name"] or ""))
	return rows


def get_summary(rows):
	return [
		{"value": len(rows), "label": _("Items Without Price"), "indicator": "Red" if rows else "Green", "datatype": "Int"},
		{
			"value": sum(1 for row in rows if flt(row["billed_at_zero"])),
			"label": _("Billed at Zero Lately"),
			"indicator": "Orange",
			"datatype": "Int",
		},
	]
