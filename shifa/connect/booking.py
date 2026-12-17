"""Public booking without an account (/book), as the Odoo suite's public booking page, and cancelling
from My Health.

Anyone picks a department, a doctor shown on the portal ("Show in Portal" on the practitioner), a
day and a free time from the doctor's own Practitioner Schedule or Practitioner Availability, as
reception's booking calendar works them out (Marley Health's slot logic), and books with their full
name and mobile. The same name (spelled as reception's duplicate check compares names) with the same
mobile is the same patient file; otherwise a new file is opened. A doctor who offers video visits
can be booked for one. The time is checked again on the server, an invisible field catches robots,
each address may book only a few times an hour, and a mobile has a limit of upcoming online
bookings. A signed-in patient cancels an upcoming appointment from My Health until the hours set in
Shifa Settings before it, unless it is already billed."""

import re
import secrets
from datetime import timedelta

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import add_days, cint, get_datetime, getdate, now_datetime, today

from shifa.reception.duplicates import normalize_name

SETTINGS = "Shifa Settings"
BOOKED = ("Scheduled", "Open", "Confirmed")
ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
GENDERS = ("Male", "Female")


def is_enabled():
	return bool(cint(frappe.db.get_single_value(SETTINGS, "public_booking_enabled")))


def check_enabled():
	if not is_enabled():
		raise frappe.PermissionError(_("Online booking is not open."))


def iraqi_mobile(value):
	"""07XXXXXXXXX, the form patient files keep, or None."""
	mobile = re.sub(r"[\s\-()]", "", (value or "").translate(ARABIC_DIGITS))
	mobile = re.sub(r"^(\+|00)964", "0", mobile)
	if re.fullmatch(r"7\d{9}", mobile):
		mobile = "0" + mobile
	return mobile if re.fullmatch(r"07\d{9}", mobile) else None


def bookable_practitioners(department=None, video=False):
	filters = {"status": "Active", "show_in_portal": 1}
	if department:
		filters["department"] = department
	if video:
		filters["shifa_offers_telemedicine"] = 1
	return frappe.get_all(
		"Healthcare Practitioner",
		filters=filters,
		fields=["name", "practitioner_name", "department", "shifa_offers_telemedicine as video"],
		order_by="practitioner_name asc",
	)


def bookable_departments():
	return sorted({p.department for p in bookable_practitioners() if p.department})


def _time(value):
	if isinstance(value, timedelta):
		return value
	parts = [int(p) for p in str(value).split(":")[:3]]
	while len(parts) < 3:
		parts.append(0)
	return timedelta(hours=parts[0], minutes=parts[1], seconds=parts[2])


def _hhmm(delta):
	minutes = int(delta.total_seconds() // 60)
	return f"{minutes // 60:02d}:{minutes % 60:02d}"


def free_slots(practitioner, date):
	"""The free start times ("HH:MM") of a doctor on a day, each with its service unit and length.

	As reception's booking calendar: the time slots of the doctor's Practitioner Schedules for the
	weekday and the doctor's Practitioner Availability, less the booked appointments (up to the
	service unit's capacity when it allows overlapping) and the doctor's unavailability, and nothing
	on a holiday or leave. A schedule without a service unit counts the doctor's own appointments."""
	from healthcare.healthcare.doctype.patient_appointment.patient_appointment import (
		check_employee_wise_availability,
		get_availability_slots,
		get_practitioner_unavailability,
	)

	date = getdate(date)
	if date < getdate(today()):
		return {}
	doc = frappe.get_doc("Healthcare Practitioner", practitioner)
	try:
		check_employee_wise_availability(date, doc)  # holiday or leave
		details = schedule_slots(doc, date, get_practitioner_unavailability)
		details += get_availability_slots(doc, date, default_appointment_type()) or []
	except frappe.ValidationError:
		frappe.clear_messages()
		return {}
	earliest = None
	if date == getdate(today()):
		now = now_datetime()
		earliest = timedelta(hours=now.hour, minutes=now.minute) + timedelta(minutes=30)
	step = timedelta(minutes=cint(frappe.db.get_value("Appointment Type", default_appointment_type(), "default_duration")) or 15)
	free = {}
	for detail in details:
		capacity = cint(detail.get("service_unit_capacity")) if cint(detail.get("allow_overlap")) else 1
		booked = []
		for a in detail.get("appointments") or []:
			if a.get("appointment_time") is None:
				continue
			start = _time(a["appointment_time"])
			booked.append((start, start + timedelta(minutes=cint(a.get("duration")) or 1)))
		for slot in detail.get("avail_slot") or []:
			# a long working period (08:00-14:00 as one row) is offered in visits of the usual length
			for start, end in pieces(_time(slot.get("from_time")), _time(slot.get("to_time")), step):
				if earliest and start < earliest:
					continue
				taken = sum(1 for b_start, b_end in booked if b_start < end and b_end > start)
				if taken < max(capacity, 1):
					free.setdefault(
						_hhmm(start),
						{"service_unit": detail.get("service_unit"), "duration": int((end - start).total_seconds() // 60)},
					)
	return dict(sorted(free.items()))


def pieces(start, end, step):
	if end - start <= step:
		return [(start, end)] if end > start else []
	out = []
	while start + step <= end:
		out.append((start, start + step))
		start += step
	return out


def schedule_slots(doc, date, get_unavailability):
	weekday = date.strftime("%A")
	details = []
	for entry in doc.practitioner_schedules:
		if not entry.schedule:
			continue
		schedule = frappe.get_cached_doc("Practitioner Schedule", entry.schedule)
		if schedule.disabled:
			continue
		slots = [row for row in schedule.time_slots if row.day == weekday]
		if not slots:
			continue
		allow_overlap, capacity = 0, 0
		filters = {"practitioner": doc.name, "appointment_date": date, "status": ("not in", ["Cancelled"])}
		if entry.service_unit:
			allow_overlap, capacity = frappe.db.get_value(
				"Healthcare Service Unit", entry.service_unit, ["overlap_appointments", "service_unit_capacity"]
			)
			if not allow_overlap:
				# the room is taken by anyone's appointment
				filters.pop("practitioner")
				filters["service_unit"] = entry.service_unit
		appointments = frappe.get_all("Patient Appointment", filters=filters, fields=["appointment_time", "duration"])
		appointments += get_unavailability(date, doc.name, doc.department, entry.service_unit)
		details.append(
			{
				"service_unit": entry.service_unit,
				"avail_slot": [{"from_time": row.from_time, "to_time": row.to_time} for row in slots],
				"appointments": appointments,
				"allow_overlap": allow_overlap,
				"service_unit_capacity": capacity,
			}
		)
	return details


def default_appointment_type():
	from shifa.setup.outpatient import APPOINTMENT_TYPES

	return frappe.db.get_single_value("Healthcare Settings", "default_appointment_type") or APPOINTMENT_TYPES[0][0]


def booking_days():
	days = cint(frappe.db.get_single_value(SETTINGS, "booking_days_ahead")) or 14
	return [add_days(today(), i) for i in range(days)]


def _check_practitioner(practitioner, video=False):
	row = frappe.db.get_value(
		"Healthcare Practitioner", practitioner, ["status", "show_in_portal", "shifa_offers_telemedicine", "department"], as_dict=True
	)
	if not row or row.status != "Active" or not cint(row.show_in_portal):
		frappe.throw(_("This doctor cannot be booked online."))
	if video and not cint(row.shifa_offers_telemedicine):
		frappe.throw(_("This doctor does not offer video visits."))
	return row


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=300, seconds=60 * 60)
def get_practitioners(department: str | None = None, video: int = 0) -> list[dict]:
	check_enabled()
	return bookable_practitioners(department, cint(video))


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=300, seconds=60 * 60)
def get_days(practitioner: str, video: int = 0) -> list[dict]:
	"""The days of the booking window with at least one free time."""
	check_enabled()
	_check_practitioner(practitioner, cint(video))
	return [{"date": str(day), "times": list(slots)} for day in booking_days() if (slots := free_slots(practitioner, day))]


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=5, seconds=60 * 60)
def book(
	full_name: str,
	mobile: str,
	gender: str,
	practitioner: str,
	date: str,
	time: str,
	video: int = 0,
	notes: str | None = None,
	website: str | None = None,
) -> dict:
	"""Book from the public page. Returns the appointment and the secret that shows its confirmation."""
	check_enabled()
	if website:  # the invisible field: only robots fill it
		raise frappe.PermissionError
	full_name = " ".join((full_name or "").split())
	if len(full_name.split(" ")) < 2 or len(full_name) > 140:
		frappe.throw(_("Please write the patient's full name (at least two names)."))
	mobile = iraqi_mobile(mobile)
	if not mobile:
		frappe.throw(_("Please write a valid mobile number, for example 07701234567."))
	if gender not in GENDERS:
		frappe.throw(_("Please choose the gender."))
	video = cint(video)
	doctor = _check_practitioner(practitioner, video)
	if str(getdate(date)) not in {str(d) for d in booking_days()}:
		frappe.throw(_("This day is not open for booking."))
	slot = free_slots(practitioner, date).get((time or "")[:5])
	if not slot:
		frappe.throw(_("This time is no longer available. Please choose another one."))

	limit = cint(frappe.db.get_single_value(SETTINGS, "booking_max_per_mobile"))
	if limit and upcoming_online_bookings(mobile) >= limit:
		frappe.throw(_("This mobile number already has {0} upcoming bookings. Please call the hospital to book more.").format(limit))

	patient = find_or_create_patient(full_name, mobile, gender)
	token = secrets.token_urlsafe(24)
	appointment_type = default_appointment_type()
	if video:
		from shifa.setup.connect import VIDEO_APPOINTMENT_TYPE

		if frappe.db.exists("Appointment Type", VIDEO_APPOINTMENT_TYPE):
			appointment_type = VIDEO_APPOINTMENT_TYPE
	appointment = frappe.get_doc(
		{
			"doctype": "Patient Appointment",
			"patient": patient,
			"practitioner": practitioner,
			"department": doctor.department,
			"appointment_type": appointment_type,
			"appointment_for": "Practitioner",
			"appointment_date": getdate(date),
			"appointment_time": f"{time[:5]}:00",
			"duration": slot["duration"] or 15,
			"service_unit": slot.get("service_unit"),
			"company": frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name"),
			"notes": (notes or "").strip()[:500] or None,
			"shifa_video_visit": video,
			"shifa_booked_online": 1,
			"shifa_booking_token": token,
		}
	)
	if cint(frappe.db.get_single_value(SETTINGS, "booking_auto_confirm")):
		appointment.status = "Confirmed"
	appointment.flags.ignore_permissions = True
	appointment.insert()
	frappe.clear_messages()
	return {"appointment": appointment.name, "token": token}


def upcoming_online_bookings(mobile):
	patients = frappe.get_all("Patient", filters={"mobile": mobile}, pluck="name")
	if not patients:
		return 0
	return frappe.db.count(
		"Patient Appointment",
		{"patient": ("in", patients), "shifa_booked_online": 1, "status": ("in", BOOKED), "appointment_date": (">=", today())},
	)


def find_or_create_patient(full_name, mobile, gender):
	key = normalize_name(full_name)
	for row in frappe.get_all("Patient", filters={"mobile": mobile}, fields=["name", "patient_name", "shifa_name_key"]):
		if (row.shifa_name_key or normalize_name(row.patient_name)) == key:
			return row.name
	parts = full_name.split(" ")
	patient = frappe.get_doc(
		{
			"doctype": "Patient",
			"first_name": parts[0],
			"middle_name": " ".join(parts[1:-1]) or None,
			"last_name": parts[-1],
			"sex": gender,
			"mobile": mobile,
			"invite_user": 0,
		}
	)
	patient.flags.ignore_permissions = True
	patient.flags.ignore_duplicate_warning = True
	patient.insert()
	return patient.name


def booking_by_token(name, token):
	"""The confirmation of a public booking, only with its secret."""
	if not name or not token:
		return None
	row = frappe.db.get_value(
		"Patient Appointment",
		name,
		["name", "patient_name", "practitioner_name", "department", "appointment_date", "appointment_time", "status", "shifa_booking_token", "shifa_video_visit"],
		as_dict=True,
	)
	if not row or not row.shifa_booking_token or not secrets.compare_digest(row.shifa_booking_token, token):
		return None
	row.pop("shifa_booking_token")
	return row


# ---------------------------------------------------------------------------------------------
# My Health
# ---------------------------------------------------------------------------------------------


def can_cancel(appointment, now=None):
	"""A patient may cancel a booked appointment that is not billed, until the hours before it."""
	if appointment.get("status") not in BOOKED or cint(appointment.get("invoiced")):
		return False
	hours = cint(frappe.db.get_single_value(SETTINGS, "booking_cancel_hours"))
	start = get_datetime(f"{appointment.appointment_date} {appointment.appointment_time or '00:00:00'}")
	return (now or now_datetime()) + timedelta(hours=hours) <= start


@frappe.whitelist(methods=["POST"])
def cancel_my_appointment(appointment: str) -> None:
	from shifa.portal import patients_of

	doc = frappe.get_doc("Patient Appointment", appointment)
	if frappe.session.user == "Guest" or doc.patient not in {p.name for p in patients_of()}:
		raise frappe.PermissionError
	if not can_cancel(doc):
		frappe.throw(_("This appointment can no longer be cancelled online. Please call the hospital."))
	from healthcare.healthcare.doctype.patient_appointment.patient_appointment import cancel_appointment

	doc.db_set("status", "Cancelled")
	doc.add_comment("Info", _("Cancelled by the patient from My Health."))
	cancel_appointment(doc.name)
	frappe.clear_messages()

