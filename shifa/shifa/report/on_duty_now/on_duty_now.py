"""Who is working now, by department and job: the shifts of the duty rosters and the on-call
duties, with each person's mobile, for the reception, the wards and the manager on call."""

import frappe
from frappe import _

from shifa.hr.roster import on_duty


def execute(filters=None):
	filters = frappe._dict(filters or {})
	rows = on_duty(
		at=filters.get("at"),
		company=filters.get("company"),
		department=filters.get("department"),
		designation=filters.get("designation"),
	)
	return columns(), rows, None, None, summary(rows)


def columns():
	return [
		{"fieldname": "department", "label": _("Department"), "fieldtype": "Link", "options": "Department", "width": 160},
		{"fieldname": "designation", "label": _("Designation"), "fieldtype": "Link", "options": "Designation", "width": 130},
		{"fieldname": "employee", "label": _("Employee"), "fieldtype": "Link", "options": "Employee", "width": 110},
		{"fieldname": "employee_name", "label": _("Employee Name"), "fieldtype": "Data", "width": 170},
		{"fieldname": "duty", "label": _("Shift"), "fieldtype": "Data", "width": 140},
		{"fieldname": "source", "label": _("Type"), "fieldtype": "Data", "width": 80},
		{"fieldname": "from_time", "label": _("From"), "fieldtype": "Datetime", "width": 145},
		{"fieldname": "to_time", "label": _("To"), "fieldtype": "Datetime", "width": 145},
		{"fieldname": "cell_number", "label": _("Mobile"), "fieldtype": "Data", "width": 120},
	]


def summary(rows):
	return [
		{"label": _("On Duty"), "value": len({r.employee for r in rows}), "datatype": "Int", "indicator": "Green"},
		{"label": _("On-Call"), "value": len({r.employee for r in rows if r.on_call}), "datatype": "Int", "indicator": "Orange"},
	]
