"""Video visits on Jitsi, as the Odoo suite's telemedicine.

An appointment is a video visit when "Video Visit" is ticked or its type is the video visit
appointment type, and only with a practitioner who offers video visits. Once booked (Scheduled,
Open or Confirmed) it gets a private room with a random, unguessable name on the video server of
Shifa Settings (meet.jit.si unless the hospital runs its own); the link goes to the patient by
WhatsApp when it is on and shows on My Health, where "Join" opens a few minutes before the time.
The doctor's "Start Video Call" records when the call started and opens the room, "End Video Call"
when it ended. The visit is billed as any consultation."""

import secrets
from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import cint, get_datetime, now_datetime

from shifa.connect import whatsapp

SETTINGS = "Shifa Settings"
DEFAULT_SERVER = "https://meet.jit.si"
BOOKED = ("Scheduled", "Open", "Confirmed")
LIVE = BOOKED + ("Checked In",)


def video_type():
	from shifa.setup.connect import VIDEO_APPOINTMENT_TYPE

	return VIDEO_APPOINTMENT_TYPE


def offers_video(practitioner):
	return bool(practitioner and cint(frappe.db.get_value("Healthcare Practitioner", practitioner, "shifa_offers_telemedicine")))


def room_url(room):
	server = (frappe.db.get_single_value(SETTINGS, "video_server_url") or DEFAULT_SERVER).strip().rstrip("/")
	return f"{server}/{room}"


def new_room():
	prefix = (frappe.db.get_single_value(SETTINGS, "video_room_prefix") or "shifa").strip() or "shifa"
	# 128 random bits: nobody finds the room without the link
	return f"{prefix}-{secrets.token_urlsafe(16)}".replace("_", "")


def validate(doc, method=None):
	"""Patient Appointment.validate (after Healthcare has set the status)."""
	if not doc.meta.has_field("shifa_video_visit"):
		return
	if doc.appointment_type and doc.appointment_type == video_type():
		doc.shifa_video_visit = 1
	if not cint(doc.shifa_video_visit):
		return
	if doc.practitioner and not offers_video(doc.practitioner):
		frappe.throw(
			_("{0} does not offer video visits.").format(doc.get("practitioner_name") or doc.practitioner),
			title=_("Video Visit"),
		)
	if doc.status in BOOKED and not doc.shifa_video_url:
		doc.shifa_video_url = room_url(new_room())


def send_video_link(doc, method=None):
	"""Patient Appointment.on_update: the room link to the patient, once."""
	if not doc.get("shifa_video_visit") or not doc.get("shifa_video_url") or doc.status not in BOOKED:
		return
	values = whatsapp.appointment_values(doc)
	values["reference"] = doc.shifa_video_url
	whatsapp.queue(whatsapp.VIDEO_VISIT_LINK, doc.patient, values, doc.doctype, doc.name)


@frappe.whitelist(methods=["POST"])
def start_video_call(appointment: str) -> str:
	"""The doctor opens the room: the start time is kept (the first start counts). Returns the link."""
	doc = frappe.get_doc("Patient Appointment", appointment)
	doc.check_permission("write")
	if not doc.get("shifa_video_visit"):
		frappe.throw(_("This appointment is not a video visit."))
	if doc.status in ("Cancelled", "Closed", "No Show"):
		frappe.throw(_("This appointment is {0}.").format(_(doc.status)))
	values = {}
	if not doc.shifa_video_url:
		values["shifa_video_url"] = room_url(new_room())
	if not doc.shifa_call_started:
		values["shifa_call_started"] = now_datetime()
	if values:
		doc.db_set(values)
	return doc.shifa_video_url


@frappe.whitelist(methods=["POST"])
def end_video_call(appointment: str) -> None:
	doc = frappe.get_doc("Patient Appointment", appointment)
	doc.check_permission("write")
	if not doc.get("shifa_call_started"):
		frappe.throw(_("The video call has not started."))
	doc.db_set("shifa_call_ended", now_datetime())


def can_join(appointment, now=None):
	"""The patient's Join button: from the minutes set in Shifa Settings before the time until an
	hour after the end, while the appointment is booked or the call is going on."""
	if not appointment.get("shifa_video_visit") or not appointment.get("shifa_video_url"):
		return False
	if appointment.get("status") not in LIVE or appointment.get("shifa_call_ended"):
		return False
	start = appointment.get("appointment_datetime") or get_datetime(f"{appointment.appointment_date} {appointment.appointment_time or '00:00:00'}")
	start = get_datetime(start)
	minutes = cint(frappe.db.get_single_value(SETTINGS, "video_join_minutes")) or 15
	end = start + timedelta(minutes=cint(appointment.get("duration")) or 15) + timedelta(hours=1)
	now = now or now_datetime()
	return start - timedelta(minutes=minutes) <= now <= end
