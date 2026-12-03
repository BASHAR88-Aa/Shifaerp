"""Items at or below their reorder level in each store, most urgent first.

Reorder levels are the ones set on each item (Item > Auto Re-order table, per warehouse).
"""

import frappe
from frappe import _
from frappe.utils import flt


def execute(filters=None):
	filters = frappe._dict(filters or {})
	rows = get_data(filters)
	return get_columns(), rows, None, None, get_summary(rows)


def get_columns():
	return [
		{"fieldname": "warehouse", "label": _("Warehouse"), "fieldtype": "Link", "options": "Warehouse", "width": 170},
		{"fieldname": "item_code", "label": _("Item"), "fieldtype": "Link", "options": "Item", "width": 150},
		{"fieldname": "item_name", "label": _("Item Name"), "fieldtype": "Data", "width": 190},
		{"fieldname": "actual_qty", "label": _("In Stock"), "fieldtype": "Float", "width": 90},
		{"fieldname": "projected_qty", "label": _("Projected Qty"), "fieldtype": "Float", "width": 100},
		{"fieldname": "reorder_level", "label": _("Reorder Level"), "fieldtype": "Float", "width": 100},
		{"fieldname": "reorder_qty", "label": _("Reorder Qty"), "fieldtype": "Float", "width": 100},
		{"fieldname": "alert", "label": _("Alert"), "fieldtype": "Data", "width": 100},
	]


def get_data(filters):
	ir = frappe.qb.DocType("Item Reorder")
	item = frappe.qb.DocType("Item")
	query = (
		frappe.qb.from_(ir)
		.join(item)
		.on(ir.parent == item.name)
		.select(
			ir.parent.as_("item_code"),
			item.item_name,
			item.item_group,
			ir.warehouse,
			ir.warehouse_reorder_level.as_("reorder_level"),
			ir.warehouse_reorder_qty.as_("reorder_qty"),
		)
		.where((item.disabled == 0) & (ir.parenttype == "Item") & (ir.warehouse_reorder_level > 0))
	)
	if filters.get("warehouse"):
		query = query.where(ir.warehouse == filters.warehouse)
	if filters.get("item_group"):
		query = query.where(item.item_group == filters.item_group)
	levels = query.run(as_dict=True)
	if filters.get("company"):
		in_company = set(frappe.get_all("Warehouse", {"company": filters.company}, pluck="name"))
		levels = [r for r in levels if r.warehouse in in_company]

	bins = {
		(b.item_code, b.warehouse): b
		for b in frappe.get_all(
			"Bin",
			filters={"item_code": ("in", list({r.item_code for r in levels}) or [""])},
			fields=["item_code", "warehouse", "actual_qty", "projected_qty"],
		)
	}
	rows = []
	for r in levels:
		b = bins.get((r.item_code, r.warehouse)) or frappe._dict(actual_qty=0, projected_qty=0)
		r.actual_qty = flt(b.actual_qty)
		r.projected_qty = flt(b.projected_qty)
		if r.actual_qty > flt(r.reorder_level):
			continue
		r.alert = _("Out of Stock") if r.actual_qty <= 0 else _("Reorder")
		r.out_of_stock = r.actual_qty <= 0
		rows.append(r)
	rows.sort(key=lambda r: (not r.out_of_stock, r.actual_qty / flt(r.reorder_level or 1)))
	return rows


def get_summary(rows):
	out = len([r for r in rows if r.out_of_stock])
	return [
		{"label": _("Out of Stock"), "value": out, "datatype": "Int", "indicator": "Red"},
		{"label": _("Reorder"), "value": len(rows) - out, "datatype": "Int", "indicator": "Orange"},
	]
