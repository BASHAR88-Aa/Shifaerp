"""Reception marks a booked patient as arrived ("Checked In").

Healthcare checks in an appointment as it is, so a patient who came on another day than the one
booked (a day early, or after the booking passed and turned "No Show") arrived on a day the
doctor's waiting list and the queue numbers do not look at. Here the appointment moves to today
first, at the time the patient came, or the next free time of the doctor."""

import datetime

import frappe
from frappe import _
from frappe.utils import flt, get_datetime, getdate, now_datetime, today

ARRIVING = ("Scheduled", "Open", "Confirmed", "No Show")


@frappe.whitelist()
def mark_arrived(appointment: str) -> dict:
	doc = frappe.get_doc("Patient Appointment", appointment)
	doc.check_permission("write")
	if doc.status not in ARRIVING:
		frappe.throw(
			_("Cannot mark a {0} appointment as arrived").format(frappe.bold(_(doc.status))),
			title=_("Not Allowed"),
		)

	booked_on = doc.appointment_date
	moved = getdate(booked_on) != getdate(today())
	if moved:
		doc.appointment_date = today()
		doc.appointment_time = free_time_from(doc, now_datetime())
		doc.position_in_queue = None

	doc.status = "Checked In"
	doc.save()
	return {"name": doc.name, "moved_from": str(booked_on) if moved else None}


def free_time_from(doc, start):
	"""The first time from `start` at which the appointment overlaps none of the doctor's or the
	patient's other appointments of the day."""
	step = datetime.timedelta(minutes=flt(doc.duration) or 15)
	at = start.replace(second=0, microsecond=0)
	end_of_day = get_datetime(today()) + datetime.timedelta(days=1)
	while at + step <= end_of_day:
		doc.appointment_time = at.time().strftime("%H:%M:%S")
		if not doc.get_overlapping_appointments():
			return doc.appointment_time
		at += step
	return start.time().strftime("%H:%M:%S")
