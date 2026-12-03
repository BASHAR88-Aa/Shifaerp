"""One row per outpatient appointment for a day, with the reception cash summary on top."""

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.date = getdate(filters.get("date") or nowdate())
	rows = get_data(filters)
	return get_columns(), rows, None, None, get_summary(rows)


def get_columns():
	return [
		{"fieldname": "appointment_time", "label": _("Time"), "fieldtype": "Time", "width": 80},
		{"fieldname": "position_in_queue", "label": _("Queue No."), "fieldtype": "Int", "width": 80},
		{
			"fieldname": "appointment",
			"label": _("Appointment"),
			"fieldtype": "Link",
			"options": "Patient Appointment",
			"width": 150,
		},
		{"fieldname": "patient", "label": _("Patient"), "fieldtype": "Link", "options": "Patient", "width": 130},
		{"fieldname": "patient_name", "label": _("Patient Name"), "fieldtype": "Data", "width": 180},
		{"fieldname": "practitioner_name", "label": _("Practitioner"), "fieldtype": "Data", "width": 160},
		{
			"fieldname": "department",
			"label": _("Medical Department"),
			"fieldtype": "Link",
			"options": "Medical Department",
			"width": 140,
		},
		{
			"fieldname": "appointment_type",
			"label": _("Appointment Type"),
			"fieldtype": "Link",
			"options": "Appointment Type",
			"width": 110,
		},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 100},
		{
			"fieldname": "mode_of_payment",
			"label": _("Mode of Payment"),
			"fieldtype": "Link",
			"options": "Mode of Payment",
			"width": 120,
		},
		{"fieldname": "paid_amount", "label": _("Paid Amount"), "fieldtype": "Currency", "width": 120},
		{
			"fieldname": "ref_sales_invoice",
			"label": _("Invoice"),
			"fieldtype": "Link",
			"options": "Sales Invoice",
			"width": 150,
		},
	]


def get_data(filters):
	conditions = {"appointment_date": filters.date, "status": ("!=", "Cancelled")}
	for field in ("practitioner", "department", "company"):
		if filters.get(field):
			conditions[field] = filters.get(field)

	return frappe.get_all(
		"Patient Appointment",
		filters=conditions,
		fields=[
			"appointment_time",
			"position_in_queue",
			"name as appointment",
			"patient",
			"patient_name",
			"practitioner_name",
			"department",
			"appointment_type",
			"status",
			"mode_of_payment",
			"paid_amount",
			"ref_sales_invoice",
		],
		order_by="appointment_time asc, position_in_queue asc",
	)


def get_summary(rows):
	total_paid = sum(flt(r.paid_amount) for r in rows)
	no_show = sum(1 for r in rows if r.status == "No Show")
	seen = sum(1 for r in rows if r.status in ("Checked In", "Checked Out", "Closed"))
	summary = [
		{"label": _("Appointments"), "value": len(rows), "datatype": "Int"},
		{"label": _("Patients Seen"), "value": seen, "datatype": "Int", "indicator": "Green"},
		{"label": _("No Show"), "value": no_show, "datatype": "Int", "indicator": "Red"},
		{"label": _("Total Collected"), "value": total_paid, "datatype": "Currency", "indicator": "Blue"},
	]

	by_mode = {}
	for r in rows:
		if flt(r.paid_amount):
			mode = r.mode_of_payment or _("Not Set")
			by_mode[mode] = by_mode.get(mode, 0) + flt(r.paid_amount)
	for mode, amount in sorted(by_mode.items()):
		summary.append({"label": mode, "value": amount, "datatype": "Currency"})
	return summary
