"""The operating room board: each theatre's operations of a day, in order, with the team and
where each operation stands (booked, scheduled, in the theatre, done)."""

import frappe
from frappe import _
from frappe.utils import format_time, get_datetime, getdate, nowdate

from shifa.setup.inpatient import UNIT_TYPES

THEATRE_TYPE = UNIT_TYPES[4][0]


def theatres():
	types = [THEATRE_TYPE]
	if frappe.get_meta("Healthcare Service Unit Type").has_field("is_ot"):
		types += frappe.get_all("Healthcare Service Unit Type", filters={"is_ot": 1}, pluck="name")
	return frappe.get_all(
		"Healthcare Service Unit",
		filters={"service_unit_type": ("in", list(set(types))), "is_group": 0},
		fields=["name", "healthcare_service_unit_name"],
		order_by="healthcare_service_unit_name asc",
	)


def _hhmm(value):
	"""A Time as "09:30"."""
	if not value:
		return ""
	hours, minutes = str(value).split(":")[:2]
	return f"{int(hours):02d}:{minutes}"


def _practitioner_name(practitioner):
	return frappe.db.get_value("Healthcare Practitioner", practitioner, "practitioner_name") if practitioner else ""


@frappe.whitelist()
def get_board(date: str | None = None) -> dict:
	if not (frappe.has_permission("Clinical Procedure", "read") or frappe.has_permission("Patient Appointment", "read")):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	day = getdate(date or nowdate())
	rooms = {room.name: {"room": room.name, "label": room.healthcare_service_unit_name, "operations": []} for room in theatres()}

	procedures = frappe.get_all(
		"Clinical Procedure",
		filters={"start_date": day, "service_unit": ("in", list(rooms) or [""]), "docstatus": ("<", 2)},
		fields=[
			"name", "service_unit", "start_time", "status", "docstatus", "patient", "patient_name", "practitioner", "procedure_template",
			"practitioner_name", "shifa_anaesthetist", "shifa_assistant", "appointment", "actual_start_datetime", "actual_end_datetime",
		],
		ignore_permissions=True,
	)
	booked_by_procedure = set()
	for p in procedures:
		booked_by_procedure.add(p.appointment)
		if p.status == "Completed":
			stage = "Finished"
		elif p.status == "In Progress":
			stage = "In the Theatre"
		else:
			stage = "Planned"
		rooms[p.service_unit]["operations"].append(
			{
				"time": _hhmm(p.start_time),
				"stage": stage,
				"stage_label": _(stage),
				"patient": p.patient_name or frappe.db.get_value("Patient", p.patient, "patient_name"),
				"operation": p.procedure_template,
				"surgeon": p.practitioner_name or _practitioner_name(p.practitioner),
				"anaesthetist": _practitioner_name(p.shifa_anaesthetist),
				"assistant": _practitioner_name(p.shifa_assistant),
				"started": format_time(get_datetime(p.actual_start_datetime), "HH:mm") if p.actual_start_datetime else "",
				"ended": format_time(get_datetime(p.actual_end_datetime), "HH:mm") if p.actual_end_datetime else "",
				"doctype": "Clinical Procedure",
				"name": p.name,
			}
		)

	# a theatre booked through an appointment before the operation record is opened
	for a in frappe.get_all(
		"Patient Appointment",
		filters={"appointment_date": day, "service_unit": ("in", list(rooms) or [""]), "status": ("not in", ("Cancelled", "No Show"))},
		fields=["name", "service_unit", "appointment_time", "duration", "patient_name", "procedure_template", "practitioner_name"],
		ignore_permissions=True,
	):
		if a.name in booked_by_procedure:
			continue
		rooms[a.service_unit]["operations"].append(
			{
				"time": _hhmm(a.appointment_time),
				"stage": "Booked",
				"stage_label": _("Booked"),
				"patient": a.patient_name,
				"operation": a.procedure_template or "",
				"surgeon": a.practitioner_name,
				"anaesthetist": "",
				"assistant": "",
				"duration": a.duration,
				"started": "",
				"ended": "",
				"doctype": "Patient Appointment",
				"name": a.name,
			}
		)

	for room in rooms.values():
		room["operations"].sort(key=lambda o: o["time"])
		stages = [o["stage"] for o in room["operations"]]
		room["now"] = "In the Theatre" in stages
	counts = {}
	for room in rooms.values():
		for o in room["operations"]:
			counts[o["stage"]] = counts.get(o["stage"], 0) + 1
	return {
		"date": str(day),
		"rooms": list(rooms.values()),
		"counts": {stage: counts.get(stage, 0) for stage in ("Booked", "Planned", "In the Theatre", "Finished")},
	}
