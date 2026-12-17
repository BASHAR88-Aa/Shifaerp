"""The dialysis unit's day: one row per machine (grouped by isolation), the patient of each shift
with the session's status, and the sessions still without a machine."""

import frappe
from frappe import _
from frappe.utils import getdate, today

from shifa.specialty.dialysis import SHIFTS

ISOLATION_ORDER = ["Negative", "HBV Positive", "HCV Positive", "HIV Positive"]
SHIFT_FIELDS = dict(zip(SHIFTS, ("morning", "midday", "afternoon")))


def execute(filters=None):
	filters = frappe._dict(filters or {})
	rows, sessions = get_rows(filters)
	return get_columns(), rows, None, None, get_summary(sessions)


def get_columns():
	columns = [
		{"fieldname": "machine", "label": _("Dialysis Machine"), "fieldtype": "Link", "options": "Dialysis Machine", "width": 150},
		{"fieldname": "isolation", "label": _("Reserved For"), "fieldtype": "Data", "width": 120},
		{"fieldname": "machine_status", "label": _("Machine Status"), "fieldtype": "Data", "width": 120},
		{"fieldname": "last_disinfection", "label": _("Last Disinfection"), "fieldtype": "Datetime", "width": 140},
	]
	for shift, field in SHIFT_FIELDS.items():
		columns.append({"fieldname": field, "label": _(shift), "fieldtype": "Data", "width": 220})
		columns.append({"fieldname": f"{field}_session", "label": _("Dialysis Session"), "fieldtype": "Link", "options": "Dialysis Session", "width": 130})
		columns.append({"fieldname": f"{field}_status", "label": _("Status"), "fieldtype": "Data", "hidden": 1})
	return columns


def get_rows(filters):
	day = getdate(filters.get("date") or today())
	session_filters = {"session_date": day, "status": ("!=", "Cancelled")}
	if filters.get("company"):
		session_filters["company"] = filters.company
	sessions = frappe.get_all(
		"Dialysis Session",
		filters=session_filters,
		fields=["name", "patient_name", "machine", "shift", "start_time", "status", "isolation"],
		order_by="start_time asc",
	)
	machines = frappe.get_all(
		"Dialysis Machine",
		filters={"disabled": 0},
		fields=["name", "isolation", "status", "last_disinfection", "sequence"],
	)
	machines.sort(key=lambda m: (ISOLATION_ORDER.index(m.isolation) if m.isolation in ISOLATION_ORDER else 9, m.sequence or 0, m.name))
	rows = []
	by_machine = {}
	for machine in machines:
		row = frappe._dict(
			machine=machine.name,
			isolation=_(machine.isolation),
			machine_status=_(machine.status),
			last_disinfection=machine.last_disinfection,
		)
		rows.append(row)
		by_machine[machine.name] = row
	unassigned = []
	for session in sessions:
		row = by_machine.get(session.machine)
		field = SHIFT_FIELDS.get(session.shift) or "morning"
		if row is None or row.get(field):
			unassigned.append((field, session))
			continue
		fill(row, field, session)
	for field, session in unassigned:
		row = frappe._dict(machine=None, isolation=_(session.isolation or "Negative"), machine_status=_("No machine"))
		fill(row, field, session)
		rows.append(row)
	return rows, sessions


def fill(row, field, session):
	row[field] = f"{session.patient_name} - {_(session.status)}"
	row[f"{field}_session"] = session.name
	row[f"{field}_status"] = session.status


def get_summary(sessions):
	count = lambda status: sum(1 for s in sessions if s.status == status)  # noqa: E731
	return [
		{"value": len(sessions), "label": _("Sessions"), "datatype": "Int", "indicator": "Blue"},
		{"value": count("On Dialysis"), "label": _("On Dialysis"), "datatype": "Int", "indicator": "Orange"},
		{"value": count("Completed"), "label": _("Completed"), "datatype": "Int", "indicator": "Green"},
		{"value": count("Missed"), "label": _("Missed"), "datatype": "Int", "indicator": "Red"},
		{"value": sum(1 for s in sessions if not s.machine), "label": _("Without a machine"), "datatype": "Int", "indicator": "Grey"},
	]
