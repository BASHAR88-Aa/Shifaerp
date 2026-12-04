"""Batches in stock that have expired or will expire soon, per warehouse, soonest first."""

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, flt, getdate, nowdate

from erpnext.stock.doctype.batch.batch import get_batch_qty

URGENT_DAYS = 30


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.days = cint(filters.get("days") or 90)
	rows = get_data(filters)
	return get_columns(), rows, None, None, get_summary(rows)


def get_columns():
	return [
		{"fieldname": "item_code", "label": _("Item"), "fieldtype": "Link", "options": "Item", "width": 140},
		{"fieldname": "item_name", "label": _("Item Name"), "fieldtype": "Data", "width": 200},
		{"fieldname": "batch_no", "label": _("Batch"), "fieldtype": "Link", "options": "Batch", "width": 130},
		{"fieldname": "expiry_date", "label": _("Expiry Date"), "fieldtype": "Date", "width": 110},
		{"fieldname": "days_left", "label": _("Days Left"), "fieldtype": "Int", "width": 90},
		{"fieldname": "expiry_status", "label": _("Expiry Status"), "fieldtype": "Data", "width": 120},
		{
			"fieldname": "warehouse",
			"label": _("Warehouse"),
			"fieldtype": "Link",
			"options": "Warehouse",
			"width": 160,
		},
		{"fieldname": "qty", "label": _("Qty"), "fieldtype": "Float", "width": 90},
		{"fieldname": "stock_uom", "label": _("UOM"), "fieldtype": "Link", "options": "UOM", "width": 80},
	]


def get_data(filters):
	today = getdate(nowdate())
	batch_filters = {
		"disabled": 0,
		"expiry_date": ("<=", add_days(today, filters.days)),
	}
	if not cint(filters.get("include_expired", 1)):
		batch_filters["expiry_date"] = ("between", (today, add_days(today, filters.days)))
	if filters.get("item_code"):
		batch_filters["item"] = filters.item_code

	batches = frappe.get_all(
		"Batch",
		filters=batch_filters,
		fields=["name", "item", "item_name", "expiry_date", "stock_uom"],
		order_by="expiry_date asc",
	)
	if filters.get("item_group"):
		in_group = set(frappe.get_all("Item", {"item_group": filters.item_group}, pluck="name"))
		batches = [b for b in batches if b.item in in_group]

	rows = []
	for batch in batches:
		for stock in get_batch_qty(batch_no=batch.name, for_stock_levels=True) or []:
			if flt(stock.get("qty")) <= 0:
				continue
			if filters.get("warehouse") and stock.get("warehouse") != filters.warehouse:
				continue
			days_left = date_diff(batch.expiry_date, today)
			rows.append(
				frappe._dict(
					item_code=batch.item,
					item_name=batch.item_name,
					batch_no=batch.name,
					expiry_date=batch.expiry_date,
					days_left=days_left,
					expiry_status=expiry_status(days_left),
					warehouse=stock.get("warehouse"),
					qty=flt(stock.get("qty")),
					stock_uom=batch.stock_uom,
				)
			)
	return rows


def expiry_status(days_left):
	if days_left < 0:
		return _("Expired")
	if days_left <= URGENT_DAYS:
		return _("Urgent")
	return _("Expiring Soon")


def get_summary(rows):
	expired = len([r for r in rows if r.days_left < 0])
	urgent = len([r for r in rows if 0 <= r.days_left <= URGENT_DAYS])
	return [
		{"label": _("Expired"), "value": expired, "datatype": "Int", "indicator": "Red"},
		{
			"label": _("Expiring within {0} days").format(URGENT_DAYS),
			"value": urgent,
			"datatype": "Int",
			"indicator": "Orange",
		},
		{"label": _("Batches Listed"), "value": len(rows), "datatype": "Int", "indicator": "Blue"},
	]
