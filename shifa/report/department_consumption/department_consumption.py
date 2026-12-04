"""What each store or department used up in a period, by item group, at stock value.

Consumption is stock that left a warehouse for good: issues, consumption entries and sales.
Transfers between the hospital's own stores are not consumption and are left out.
"""

import frappe
from frappe import _
from frappe.utils import flt, get_first_day, getdate, nowdate


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.from_date = getdate(filters.get("from_date") or get_first_day(nowdate()))
	filters.to_date = getdate(filters.get("to_date") or nowdate())
	rows = get_data(filters)
	return get_columns(filters), rows, None, None, get_summary(rows)


def get_columns(filters):
	columns = [
		{"fieldname": "warehouse", "label": _("Warehouse"), "fieldtype": "Link", "options": "Warehouse", "width": 180},
		{"fieldname": "item_group", "label": _("Item Group"), "fieldtype": "Link", "options": "Item Group", "width": 150},
	]
	if filters.get("by_item"):
		columns += [
			{"fieldname": "item_code", "label": _("Item"), "fieldtype": "Link", "options": "Item", "width": 150},
			{"fieldname": "item_name", "label": _("Item Name"), "fieldtype": "Data", "width": 180},
		]
	return columns + [
		{"fieldname": "qty", "label": _("Qty"), "fieldtype": "Float", "width": 90},
		{"fieldname": "value", "label": _("Value"), "fieldtype": "Currency", "width": 140},
	]


def get_data(filters):
	sle = frappe.qb.DocType("Stock Ledger Entry")
	item = frappe.qb.DocType("Item")
	query = (
		frappe.qb.from_(sle)
		.join(item)
		.on(sle.item_code == item.name)
		.select(
			sle.warehouse,
			item.item_group,
			sle.item_code,
			item.item_name,
			sle.actual_qty,
			sle.stock_value_difference,
			sle.voucher_type,
			sle.voucher_no,
		)
		.where(
			(sle.is_cancelled == 0)
			& (sle.actual_qty < 0)
			& (sle.posting_date >= filters.from_date)
			& (sle.posting_date <= filters.to_date)
		)
	)
	if filters.get("company"):
		query = query.where(sle.company == filters.company)
	if filters.get("warehouse"):
		query = query.where(sle.warehouse == filters.warehouse)
	entries = query.run(as_dict=True)

	stock_entries = {e.voucher_no for e in entries if e.voucher_type == "Stock Entry"}
	transfers = set(
		frappe.get_all(
			"Stock Entry",
			filters={"name": ("in", list(stock_entries) or [""]), "purpose": ("in", ("Material Transfer", "Material Transfer for Manufacture", "Send to Subcontractor"))},
			pluck="name",
		)
	)

	grouped = {}
	for e in entries:
		if e.voucher_type == "Stock Entry" and e.voucher_no in transfers:
			continue
		key = (e.warehouse, e.item_group, e.item_code if filters.get("by_item") else None)
		row = grouped.setdefault(
			key,
			frappe._dict(warehouse=e.warehouse, item_group=e.item_group, item_code=key[2], item_name=e.item_name if key[2] else None, qty=0, value=0),
		)
		row.qty += -flt(e.actual_qty)
		row.value += -flt(e.stock_value_difference)
	return sorted(grouped.values(), key=lambda r: -r.value)


def get_summary(rows):
	by_warehouse = {}
	for r in rows:
		by_warehouse[r.warehouse] = by_warehouse.get(r.warehouse, 0) + r.value
	summary = [{"label": _("Total Consumption"), "value": sum(by_warehouse.values()), "datatype": "Currency", "indicator": "Blue"}]
	top = max(by_warehouse.items(), key=lambda kv: kv[1], default=None)
	if top:
		summary.append({"label": _("Highest: {0}").format(top[0]), "value": top[1], "datatype": "Currency", "indicator": "Orange"})
	return summary
