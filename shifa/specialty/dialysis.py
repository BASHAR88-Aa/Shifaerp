"""Haemodialysis unit: the dialysis patient's profile (vascular access, dry weight, viral status,
weekly schedule), machines reserved by isolation group, session charting with URR and single-pool
Kt/V (Daugirdas II, as the Odoo suite computes them), the week's sessions from the schedules, and
billing each completed session through "Get Items From > Healthcare Services"."""

import math

import frappe
from frappe import _
from frappe.utils import add_days, flt, get_time, getdate, today

WEEKDAYS = {"Monday": 0, "Tuesday": 1, "Wednesday": 2, "Thursday": 3, "Friday": 4, "Saturday": 5, "Sunday": 6}
SHIFT_TIMES = {"Morning (07:00)": "07:00:00", "Midday (11:30)": "11:30:00", "Afternoon (16:00)": "16:00:00"}
SHIFTS = list(SHIFT_TIMES)
ACTIVE = ("Scheduled", "On Dialysis")
KTV_TARGET = 1.2
URR_TARGET = 65
HYPOTENSION_SBP = 90
# what the profile gives a new session
PRESCRIPTION = ("dialyser", "dialysate", "duration", "blood_flow", "dialysate_flow", "heparin_bolus", "heparin_hourly")


def isolation_of(hbv, hcv, hiv):
	"""The machine group a patient must use: HBV first (the most transmissible), then HCV, then HIV."""
	if hbv == "Positive":
		return "HBV Positive"
	if hcv == "Positive":
		return "HCV Positive"
	if hiv == "Positive":
		return "HIV Positive"
	return "Negative"


def patient_isolation(patient):
	return frappe.db.get_value("Dialysis Patient", patient, "isolation") or "Negative"


def adequacy(pre_urea, post_urea, hours, uf_litres, post_weight):
	"""URR (%), single-pool Kt/V by Daugirdas' second generation formula, and whether the session was
	adequate (Kt/V >= 1.2 and URR >= 65%):
	Kt/V = -ln(R - 0.008 x t) + (4 - 3.5 x R) x UF / W, R = post urea / pre urea, t in hours,
	UF in litres, W the post-dialysis weight in kg."""
	pre_urea, post_urea = flt(pre_urea), flt(post_urea)
	if not (pre_urea and post_urea and post_urea < pre_urea):
		return 0.0, 0.0, False
	ratio = post_urea / pre_urea
	urr = (1 - ratio) * 100
	hours = flt(hours) or 4
	uf_term = (4 - 3.5 * ratio) * flt(uf_litres) / flt(post_weight) if flt(post_weight) else 0
	ktv = -math.log(ratio - 0.008 * hours) + uf_term if ratio - 0.008 * hours > 0 else 0
	return urr, ktv, ktv >= KTV_TARGET and urr >= URR_TARGET


def check_isolation(patient, machine):
	if not machine:
		return
	status = patient_isolation(patient)
	machine_status = frappe.db.get_value("Dialysis Machine", machine, "isolation") or "Negative"
	if machine_status != status:
		frappe.throw(
			_(
				"Infection control: {0} ({1}) cannot be dialysed on {2}, which is reserved for {3} patients."
			).format(frappe.db.get_value("Patient", patient, "patient_name") or patient, _(status), machine, _(machine_status)),
			title=_("Wrong Dialysis Machine"),
		)


def _minutes(time):
	time = get_time(time)
	return time.hour * 60 + time.minute


def machine_busy(machine, session_date, start_time, duration, exclude=None):
	"""Another active session on the machine whose time overlaps."""
	start = _minutes(start_time)
	end = start + flt(duration or 4) * 60
	filters = {"machine": machine, "session_date": session_date, "status": ("in", ACTIVE)}
	if exclude:
		filters["name"] = ("!=", exclude)
	for other in frappe.get_all("Dialysis Session", filters=filters, fields=["name", "start_time", "duration"]):
		other_start = _minutes(other.start_time or "00:00:00")
		if other_start < end and other_start + flt(other.duration or 4) * 60 > start:
			return other.name
	return None


@frappe.whitelist()
def generate_week(start: str | None = None) -> list[str]:
	"""Create the sessions of the 7 days from a date (today by default) from the active patients'
	weekly schedules. A patient who already has a session that day is skipped; a machine already
	booked at that time is left empty for the nurse to assign on the board."""
	frappe.has_permission("Dialysis Session", "create", throw=True)
	start = getdate(start or today())
	profiles = frappe.get_all("Dialysis Patient", filters={"active": 1}, pluck="name")
	created = []
	for offset in range(7):
		day = add_days(start, offset)
		weekday = getdate(day).weekday()
		for name in profiles:
			profile = frappe.get_doc("Dialysis Patient", name)
			for slot in profile.schedule:
				if WEEKDAYS.get(slot.weekday) != weekday:
					continue
				if frappe.db.exists(
					"Dialysis Session", {"patient": profile.patient, "session_date": day, "status": ("!=", "Cancelled")}
				):
					continue
				start_time = SHIFT_TIMES[slot.shift]
				machine = slot.machine
				if machine and (
					machine_busy(machine, day, start_time, profile.duration)
					or frappe.db.get_value("Dialysis Machine", machine, "isolation") != profile.isolation
				):
					machine = None
				session = frappe.get_doc(
					{
						"doctype": "Dialysis Session",
						"patient": profile.patient,
						"session_date": day,
						"shift": slot.shift,
						"start_time": start_time,
						"machine": machine,
						"practitioner": profile.practitioner,
					}
				)
				session.insert()
				created.append(session.name)
	return created


def generate_coming_week():
	"""Daily: keep the coming week's sessions created."""
	generate_week()


@frappe.whitelist()
def open_profile(patient: str) -> dict:
	frappe.has_permission("Dialysis Patient", "read", throw=True)
	if frappe.db.exists("Dialysis Patient", patient):
		return {"name": patient}
	return {"new": {"patient": patient}}


@frappe.whitelist()
def new_session(patient: str, encounter: str | None = None) -> dict:
	"""Today's session of the patient, or the values of a new one."""
	frappe.has_permission("Dialysis Session", "read", throw=True)
	name = frappe.db.get_value("Dialysis Session", {"patient": patient, "session_date": today(), "status": ("!=", "Cancelled")})
	if name:
		return {"name": name}
	values = {"patient": patient, "session_date": today()}
	if encounter:
		values["practitioner"] = frappe.db.get_value("Patient Encounter", encounter, "practitioner")
	return {"new": values}


def dialysis_item():
	return frappe.db.get_single_value("Shifa Settings", "dialysis_item")


def unbilled_dialysis_sessions(patient, company):
	"""Rows for "Get Items From > Healthcare Services": each completed session not invoiced yet."""
	item = dialysis_item()
	if not item:
		return []
	from shifa.surgery.charges import selling_rate

	rate = selling_rate(item)
	sessions = frappe.get_all(
		"Dialysis Session",
		filters={"patient": patient, "status": "Completed", "invoiced": 0, "company": company},
		fields=["name", "session_date"],
		order_by="session_date asc",
	)
	return [
		{"service": item, "reference_type": "Dialysis Session", "reference_name": s.name, "qty": 1, "rate": rate}
		for s in sessions
	]
