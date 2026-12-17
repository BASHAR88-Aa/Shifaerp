"""The blood bank's stock: available, unexpired units by blood group and component, and how many of
them expire within three days."""

import frappe
from frappe import _
from frappe.utils import add_days, today

from shifa.support.blood_bank import COMPONENTS, GROUPS, stock_summary

EXPIRING_DAYS = 3


def execute(filters=None):
	filters = frappe._dict(filters or {})
	counts = stock_summary(filters.company)
	columns = [{"fieldname": "blood_group", "label": _("Blood Group"), "fieldtype": "Data", "width": 130}]
	columns += [{"fieldname": frappe.scrub(c), "label": _(c), "fieldtype": "Int", "width": 140} for c in COMPONENTS]
	columns += [
		{"fieldname": "total", "label": _("Total"), "fieldtype": "Int", "width": 90},
		{"fieldname": "expiring", "label": _("Expiring in 3 Days"), "fieldtype": "Int", "width": 140},
	]
	expiring = {}
	unit_filters = {"status": "Available", "expiry_date": ("between", [today(), add_days(today(), EXPIRING_DAYS)])}
	if filters.company:
		unit_filters["company"] = ("in", [filters.company, "", None])
	for group in frappe.get_all("Blood Unit", filters=unit_filters, pluck="blood_group"):
		expiring[group] = expiring.get(group, 0) + 1
	data = []
	for group in GROUPS:
		row = {"blood_group": _(group)}
		for component in COMPONENTS:
			row[frappe.scrub(component)] = counts.get((group, component), 0)
		row["total"] = sum(row[frappe.scrub(c)] for c in COMPONENTS)
		row["expiring"] = expiring.get(group, 0)
		data.append(row)
	summary = [
		{"label": _(c), "value": sum(counts.get((g, c), 0) for g in GROUPS), "indicator": "Blue", "datatype": "Int"} for c in COMPONENTS
	]
	return columns, data, None, None, summary
