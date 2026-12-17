"""The register of medico-legal emergency cases (road accidents, assaults, burns, poisonings...)
with the police report, the police station and when the police were told, as the hospital keeps
it for the police and the courts."""

import frappe
from frappe import _
from frappe.utils import add_days, getdate, nowdate


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.from_date = getdate(filters.get("from_date") or add_days(nowdate(), -30))
	filters.to_date = getdate(filters.get("to_date") or nowdate())
	rows = get_rows(filters)
	return columns(), rows, None, None, summary(rows)


def columns():
	return [
		{"fieldname": "arrival_datetime", "label": _("Arrival"), "fieldtype": "Datetime", "width": 145},
		{"fieldname": "name", "label": _("Emergency Record"), "fieldtype": "Link", "options": "Emergency Record", "width": 140},
		{"fieldname": "patient_name", "label": _("Patient Name"), "fieldtype": "Data", "width": 160},
		{"fieldname": "file_number", "label": _("File Number"), "fieldtype": "Data", "width": 90},
		{"fieldname": "patient_age", "label": _("Age"), "fieldtype": "Data", "width": 90},
		{"fieldname": "gender", "label": _("Gender"), "fieldtype": "Data", "width": 70},
		{"fieldname": "case_type", "label": _("Case Type"), "fieldtype": "Data", "width": 140},
		{"fieldname": "chief_complaint", "label": _("Chief Complaint"), "fieldtype": "Data", "width": 180},
		{"fieldname": "brought_by", "label": _("Brought By / Companion"), "fieldtype": "Data", "width": 140},
		{"fieldname": "police_report_number", "label": _("Police Report No."), "fieldtype": "Data", "width": 120},
		{"fieldname": "police_station", "label": _("Police Station"), "fieldtype": "Data", "width": 130},
		{"fieldname": "police_notified_at", "label": _("Police Notified At"), "fieldtype": "Datetime", "width": 145},
		{"fieldname": "practitioner_name", "label": _("Practitioner"), "fieldtype": "Data", "width": 140},
		{"fieldname": "disposition", "label": _("Disposition"), "fieldtype": "Data", "width": 130},
	]


def get_rows(filters):
	conditions = {
		"shifa_medico_legal": 1,
		"arrival_datetime": ("between", (f"{filters.from_date} 00:00:00", f"{filters.to_date} 23:59:59")),
		"status": ("!=", "Cancelled"),
	}
	for field, column in (("company", "company"), ("case_type", "shifa_case_type")):
		if filters.get(field):
			conditions[column] = filters.get(field)
	records = frappe.get_all(
		"Emergency Record",
		filters=conditions,
		fields=[
			"name", "arrival_datetime", "patient", "patient_name", "patient_age", "patient_sex", "gender",
			"chief_complaint", "shifa_case_type", "shifa_brought_by", "shifa_police_report_number",
			"shifa_police_station", "shifa_police_notified_at", "attending_practitioner", "disposition",
		],
		order_by="arrival_datetime asc",
	)
	for row in records:
		row.file_number = frappe.db.get_value("Patient", row.patient, "shifa_file_number") if row.patient else None
		sex = row.patient_sex or row.gender
		row.gender = _(sex) if sex else None
		row.case_type = _(row.shifa_case_type) if row.shifa_case_type else None
		row.brought_by = row.shifa_brought_by
		row.police_report_number = row.shifa_police_report_number
		row.police_station = row.shifa_police_station
		row.police_notified_at = row.shifa_police_notified_at
		row.practitioner_name = (
			frappe.db.get_value("Healthcare Practitioner", row.attending_practitioner, "practitioner_name")
			if row.attending_practitioner
			else None
		)
		row.disposition = _(row.disposition) if row.disposition else None
	return records


def summary(rows):
	without_report = [r for r in rows if not r.police_report_number]
	return [
		{"label": _("Medico-Legal Cases"), "value": len(rows), "datatype": "Int"},
		{
			"label": _("Without Police Report No."),
			"value": len(without_report),
			"datatype": "Int",
			"indicator": "Red" if without_report else "Green",
		},
	]
