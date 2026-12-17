"""How fast the emergency department moves: arrival to triage, to the doctor, and to disposition, per visit."""

import frappe
from frappe import _
from frappe.utils import add_days, flt, get_datetime, getdate, nowdate, time_diff_in_seconds


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.from_date = getdate(filters.get("from_date") or add_days(nowdate(), -6))
	filters.to_date = getdate(filters.get("to_date") or nowdate())
	rows = get_rows(filters)
	return columns(), rows, None, chart(rows), summary(rows)


def columns():
	return [
		{"fieldname": "name", "label": _("Emergency Record"), "fieldtype": "Link", "options": "Emergency Record", "width": 140},
		{"fieldname": "arrival_datetime", "label": _("Arrival"), "fieldtype": "Datetime", "width": 150},
		{"fieldname": "patient_name", "label": _("Patient Name"), "fieldtype": "Data", "width": 160},
		{"fieldname": "arrival_mode", "label": _("Arrival Mode"), "fieldtype": "Data", "width": 100},
		{"fieldname": "triage_level", "label": _("Triage Level"), "fieldtype": "Link", "options": "Triage Level", "width": 110},
		{"fieldname": "esi_level", "label": _("ESI Level"), "fieldtype": "Data", "width": 120},
		{"fieldname": "to_triage", "label": _("Minutes to Triage"), "fieldtype": "Int", "width": 120},
		{"fieldname": "to_doctor", "label": _("Minutes to Doctor"), "fieldtype": "Int", "width": 120},
		{"fieldname": "stay_hours", "label": _("Hours in ED"), "fieldtype": "Float", "precision": 1, "width": 100},
		{"fieldname": "disposition", "label": _("Disposition"), "fieldtype": "Data", "width": 130},
		{"fieldname": "attending_practitioner", "label": _("Practitioner"), "fieldtype": "Link", "options": "Healthcare Practitioner", "width": 140},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 110},
	]


def get_rows(filters):
	conditions = {
		"arrival_datetime": ("between", (f"{filters.from_date} 00:00:00", f"{filters.to_date} 23:59:59")),
		"status": ("!=", "Cancelled"),
	}
	for field in ("company", "triage_level", "disposition"):
		if filters.get(field):
			conditions[field] = filters.get(field)
	records = frappe.get_all(
		"Emergency Record",
		filters=conditions,
		fields=[
			"name", "arrival_datetime", "patient_name", "arrival_mode", "triage_level", "triage_datetime",
			"disposition", "disposition_datetime", "attending_practitioner", "status",
			"shifa_esi_level", "shifa_doctor_seen_at",
		],
		order_by="arrival_datetime desc",
	)
	for row in records:
		arrival = get_datetime(row.arrival_datetime)
		row.to_triage = (
			max(0, round(time_diff_in_seconds(row.triage_datetime, arrival) / 60)) if row.triage_datetime else None
		)
		row.to_doctor = (
			max(0, round(time_diff_in_seconds(row.shifa_doctor_seen_at, arrival) / 60)) if row.shifa_doctor_seen_at else None
		)
		row.esi_level = _(row.shifa_esi_level) if row.shifa_esi_level else None
		row.stay_hours = (
			flt(time_diff_in_seconds(row.disposition_datetime, arrival) / 3600, 1) if row.disposition_datetime else None
		)
		row.arrival_mode = _(row.arrival_mode) if row.arrival_mode else None
		row.disposition_code = row.disposition
		row.disposition = _(row.disposition) if row.disposition else None
		row.status = _(row.status) if row.status else None
	return records


def _average(values):
	values = [v for v in values if v is not None]
	return flt(sum(values) / len(values), 1) if values else 0


def summary(rows):
	left = [r for r in rows if r.disposition_code == "Left Without Being Seen"]
	admitted = [r for r in rows if r.disposition_code == "Admitted"]
	return [
		{"label": _("Visits"), "value": len(rows), "datatype": "Int"},
		{"label": _("Average Minutes to Triage"), "value": _average([r.to_triage for r in rows]), "datatype": "Float"},
		{"label": _("Average Minutes to Doctor"), "value": _average([r.to_doctor for r in rows]), "datatype": "Float"},
		{"label": _("Average Hours in ED"), "value": _average([r.stay_hours for r in rows]), "datatype": "Float"},
		{"label": _("Admitted"), "value": len(admitted), "datatype": "Int", "indicator": "Blue"},
		{"label": _("Left Without Being Seen"), "value": len(left), "datatype": "Int", "indicator": "Red" if left else "Green"},
	]


def chart(rows):
	by_level = {}
	for row in rows:
		by_level[row.triage_level or _("Not Triaged")] = by_level.get(row.triage_level or _("Not Triaged"), 0) + 1
	if not by_level:
		return None
	return {
		"data": {"labels": list(by_level), "datasets": [{"name": _("Visits"), "values": list(by_level.values())}]},
		"type": "bar",
	}
