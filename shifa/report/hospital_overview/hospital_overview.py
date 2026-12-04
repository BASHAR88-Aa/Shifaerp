"""One page for management: revenue by service line, cash in, what is owed, and patient activity."""

import frappe
from frappe import _
from frappe.utils import flt, get_first_day, getdate, nowdate

from shifa.management import activity, bed_occupancy, cash_received, outstanding, revenue_by_service_line


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.company = filters.get("company") or frappe.defaults.get_user_default("Company") or frappe.db.get_value("Company", {})
	filters.from_date = getdate(filters.get("from_date") or get_first_day(nowdate()))
	filters.to_date = getdate(filters.get("to_date") or nowdate())

	lines = revenue_by_service_line(filters.company, filters.from_date, filters.to_date)
	total = sum(line.amount for line in lines)
	rows = [
		{
			"service_line": _(line.line),
			"invoices": len(line.invoices),
			"amount": line.amount,
			"share": flt(line.amount * 100 / total, 1) if total else 0,
		}
		for line in lines
	]
	return columns(), rows, None, chart(rows), summary(filters, total)


def columns():
	return [
		{"fieldname": "service_line", "label": _("Service Line"), "fieldtype": "Data", "width": 200},
		{"fieldname": "invoices", "label": _("Invoices"), "fieldtype": "Int", "width": 100},
		{"fieldname": "amount", "label": _("Revenue"), "fieldtype": "Currency", "width": 160},
		{"fieldname": "share", "label": _("Share %"), "fieldtype": "Percent", "width": 100},
	]


def chart(rows):
	rows = [r for r in rows if r["amount"]]
	if not rows:
		return None
	return {
		"data": {
			"labels": [r["service_line"] for r in rows],
			"datasets": [{"name": _("Revenue"), "values": [r["amount"] for r in rows]}],
		},
		"type": "donut",
		"fieldtype": "Currency",
	}


def summary(filters, total):
	company = filters.company
	cash = cash_received(company, filters.from_date, filters.to_date)
	patients_owe, contracts_owe = outstanding(company)
	counts = activity(company, filters.from_date, filters.to_date)
	occupied, beds = bed_occupancy(company)
	return [
		{"label": _("Revenue"), "value": total, "datatype": "Currency", "indicator": "Blue"},
		{"label": _("Cash Received"), "value": cash, "datatype": "Currency", "indicator": "Green"},
		{"label": _("Owed by Patients"), "value": patients_owe, "datatype": "Currency", "indicator": "Orange"},
		{"label": _("Owed by Contracts"), "value": contracts_owe, "datatype": "Currency", "indicator": "Orange"},
		{"label": _("New Patients"), "value": counts.new_patients, "datatype": "Int"},
		{"label": _("Outpatient Visits"), "value": counts.outpatient_visits, "datatype": "Int"},
		{"label": _("Emergency Visits"), "value": counts.emergency_visits, "datatype": "Int"},
		{"label": _("Admissions"), "value": counts.admissions, "datatype": "Int"},
		{"label": _("Discharges"), "value": counts.discharges, "datatype": "Int"},
		{
			"label": _("Beds Occupied Now"),
			"value": f"{occupied} / {beds}",
			"datatype": "Data",
			"indicator": "Red" if beds and occupied / beds > 0.85 else "Green",
		},
	]
