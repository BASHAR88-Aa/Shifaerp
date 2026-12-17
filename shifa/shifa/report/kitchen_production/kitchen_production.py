"""The kitchen's production for a day: how many meals of each diet for each meal, from the day's meal
sheets, with the companion meals and the NPO patients who get none."""

import frappe
from frappe import _
from frappe.utils import cint, today

from shifa.support.kitchen import MEALS


def execute(filters=None):
	filters = frappe._dict(filters or {})
	day = filters.date or today()
	sheet_filters = {"meal_date": day}
	if filters.company:
		sheet_filters["company"] = filters.company
	sheets = {s.name: s.meal for s in frappe.get_all("Meal Sheet", filters=sheet_filters, fields=["name", "meal"])}
	columns = [{"fieldname": "diet_type", "label": _("Diet Type"), "fieldtype": "Link", "options": "Diet Type", "width": 220}]
	columns += [{"fieldname": frappe.scrub(m), "label": _(m), "fieldtype": "Int", "width": 110} for m in MEALS]
	columns.append({"fieldname": "total", "label": _("Total"), "fieldtype": "Int", "width": 100})
	if not sheets:
		return columns, []
	lines = frappe.get_all(
		"Meal Sheet Patient",
		filters={"parenttype": "Meal Sheet", "parent": ("in", list(sheets))},
		fields=["parent", "diet_type", "is_npo", "companion_meals"],
	)
	order = {d.name: d.sequence for d in frappe.get_all("Diet Type", fields=["name", "sequence"])}
	rows = {}
	companions = {}
	for line in lines:
		meal = frappe.scrub(sheets[line.parent])
		row = rows.setdefault(line.diet_type, {"diet_type": line.diet_type, "npo": line.is_npo})
		row[meal] = row.get(meal, 0) + 1
		companions[meal] = companions.get(meal, 0) + cint(line.companion_meals)
	data = sorted(rows.values(), key=lambda r: (r["npo"], order.get(r["diet_type"], 99)))
	if any(companions.values()):
		data.append({"diet_type": _("Companion Meals"), **companions})
	for row in data:
		row["total"] = sum(row.get(frappe.scrub(m), 0) for m in MEALS)
	return columns, data
