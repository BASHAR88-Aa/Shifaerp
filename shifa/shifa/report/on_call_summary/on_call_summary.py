"""On-call duties per employee for a period, and how much is still to go to payroll."""

import frappe
from frappe import _
from frappe.utils import flt, get_first_day, get_last_day, getdate, nowdate


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.from_date = getdate(filters.get("from_date") or get_first_day(nowdate()))
	filters.to_date = getdate(filters.get("to_date") or get_last_day(nowdate()))
	rows = get_rows(filters)
	return columns(), rows, None, None, summary(rows)


def columns():
	return [
		{"fieldname": "employee", "label": _("Employee"), "fieldtype": "Link", "options": "Employee", "width": 130},
		{"fieldname": "employee_name", "label": _("Employee Name"), "fieldtype": "Data", "width": 170},
		{"fieldname": "department", "label": _("Department"), "fieldtype": "Link", "options": "Department", "width": 150},
		{"fieldname": "day", "label": _("Day Duty"), "fieldtype": "Int", "width": 70},
		{"fieldname": "night", "label": _("Night Duty"), "fieldtype": "Int", "width": 70},
		{"fieldname": "full_day", "label": _("24-Hour Duty"), "fieldtype": "Int", "width": 80},
		{"fieldname": "amount", "label": _("Amount"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "unposted", "label": _("Not Posted"), "fieldtype": "Currency", "width": 120},
	]


def get_rows(filters):
	conditions = {"docstatus": 1, "duty_date": ("between", (filters.from_date, filters.to_date))}
	for field in ("company", "department", "employee"):
		if filters.get(field):
			conditions[field] = filters.get(field)
	duties = frappe.get_all(
		"On Call Duty",
		filters=conditions,
		fields=["employee", "employee_name", "department", "duty_type", "amount", "additional_salary"],
		order_by="employee_name",
	)
	key = {"Day Duty": "day", "Night Duty": "night", "24-Hour Duty": "full_day"}
	rows = {}
	for d in duties:
		row = rows.setdefault(
			d.employee,
			frappe._dict(employee=d.employee, employee_name=d.employee_name, department=d.department, day=0, night=0, full_day=0, amount=0, unposted=0),
		)
		row[key[d.duty_type]] += 1
		row.amount += flt(d.amount)
		if not d.additional_salary:
			row.unposted += flt(d.amount)
	return list(rows.values())


def summary(rows):
	return [
		{"label": _("Duties"), "value": sum(r.day + r.night + r.full_day for r in rows), "datatype": "Int"},
		{"label": _("Amount"), "value": sum(r.amount for r in rows), "datatype": "Currency"},
		{"label": _("Not Posted"), "value": sum(r.unposted for r in rows), "datatype": "Currency", "indicator": "Orange"},
	]
