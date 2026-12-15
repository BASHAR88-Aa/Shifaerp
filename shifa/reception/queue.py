"""The waiting-room screen: for each doctor seeing patients today, who is with the doctor and who
waits next, in the order reception checked them in.

A patient is "with the doctor" once the doctor opens their visit (a draft Patient Encounter of
the appointment), and leaves the screen when the visit is submitted (Healthcare closes the
appointment). Only the queue number and the first name are shown: the screen hangs in a public
room."""

import frappe
from frappe import _
from frappe.utils import today

WAITING_SHOWN = 6


def is_staff():
	"""Hospital staff, not patients of the portal."""
	user = frappe.session.user
	return user != "Guest" and frappe.get_cached_value("User", user, "user_type") == "System User"


def first_name(patient_name):
	return (patient_name or "").strip().split(" ")[0]


@frappe.whitelist()
def get_queue(department: str | None = None) -> dict:
	if not is_staff():
		frappe.throw(_("Not permitted"), frappe.PermissionError)

	filters = {"appointment_date": today(), "status": ("in", ("Checked In", "Closed"))}
	if department:
		filters["department"] = department
	# the screen shows numbers and first names to the room, whatever the account may open
	appointments = frappe.get_all(
		"Patient Appointment",
		filters=filters,
		fields=["name", "status", "practitioner", "practitioner_name", "department", "patient_name", "position_in_queue", "appointment_time"],
		order_by="position_in_queue asc, appointment_time asc",
		ignore_permissions=True,
	)
	# Healthcare closes the appointment as soon as the doctor opens the visit; it is still open
	# (a draft encounter) while the patient is in the room
	closed = [a.name for a in appointments if a.status == "Closed"]
	in_room = set(
		frappe.get_all(
			"Patient Encounter",
			filters={"appointment": ("in", closed), "docstatus": 0},
			pluck="appointment",
			ignore_permissions=True,
		)
		if closed
		else []
	)
	appointments = [a for a in appointments if a.status == "Checked In" or a.name in in_room]

	doctors = {}
	for appointment in appointments:
		doctor = doctors.setdefault(
			appointment.practitioner,
			{
				"practitioner": appointment.practitioner,
				"name": appointment.practitioner_name or appointment.practitioner,
				"department": _(appointment.department) if appointment.department else "",
				"current": None,
				"waiting": [],
				"waiting_count": 0,
			},
		)
		entry = {"number": appointment.position_in_queue or "", "name": first_name(appointment.patient_name)}
		if appointment.name in in_room and not doctor["current"]:
			doctor["current"] = entry
		else:
			doctor["waiting_count"] += 1
			if len(doctor["waiting"]) < WAITING_SHOWN:
				doctor["waiting"].append(entry)

	company = frappe.defaults.get_user_default("Company") or frappe.db.get_value("Company", {}, "name")
	return {
		"hospital": company or "",
		"doctors": sorted(doctors.values(), key=lambda d: d["name"]),
	}


def number_in_queue(doc, method=None):
	"""Patient Appointment.before_validate: number the patient in the doctor's queue of the day
	when reception checks them in (1, 2, 3 ...), the number the waiting-room screen calls.
	Healthcare numbers the queue of each time slot instead, so every patient of a doctor who books
	a slot per patient was number 1."""
	if doc.status != "Checked In" or doc.position_in_queue or not doc.practitioner:
		return
	last = frappe.db.sql(
		"""select max(position_in_queue) from `tabPatient Appointment`
		where practitioner = %s and appointment_date = %s and name != %s""",
		(doc.practitioner, doc.appointment_date, doc.name or ""),
	)[0][0]
	doc.position_in_queue = (last or 0) + 1
