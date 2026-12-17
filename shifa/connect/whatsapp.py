"""WhatsApp notices to patients, as the Odoo suite sends them.

A message is queued for an event (appointment booked, reminder, lab results ready, discharge,
vaccination due, video visit link) from the hospital's template for that event, with the
placeholders {patient} {doctor} {date} {reference} {hospital}. A job sends the queue every five
minutes through the Meta WhatsApp Cloud API (the approved template by name, its body parameters in
the order patient, doctor, date, reference) or a plain HTTP/JSON gateway ({"to", "body"}); a
failed message is retried up to three times with the error kept. In test mode, or before the
access token is entered, nothing leaves the hospital: the message is kept as "Not Sent (Test Mode)"
so the texts can be checked."""

import json
import re

import frappe
import requests
from frappe import _
from frappe.utils import add_to_date, cint, format_datetime, getdate, now_datetime, today

SETTINGS = "Shifa Settings"
MAX_ATTEMPTS = 3
TIMEOUT = 15
DEFAULT_COUNTRY_CODE = "964"
DEFAULT_META_URL = "https://graph.facebook.com/v21.0"
PARAMS = ("patient", "doctor", "date", "reference")
ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
OPEN_APPOINTMENT = ("Scheduled", "Open", "Confirmed")

APPOINTMENT_BOOKED = "Appointment Booked"
APPOINTMENT_REMINDER = "Appointment Reminder"
LAB_RESULTS_READY = "Lab Results Ready"
DISCHARGE = "Discharge"
VACCINATION_DUE = "Vaccination Due"
VIDEO_VISIT_LINK = "Video Visit Link"


class ProviderError(Exception):
	pass


class _SafeDict(dict):
	def __missing__(self, key):
		return "{" + key + "}"


def render(body, values):
	"""The template text with its placeholders filled; an unknown placeholder is left as it is."""
	return (body or "").format_map(_SafeDict({k: v if v is not None else "" for k, v in values.items()}))


def normalize_phone(phone, country_code=DEFAULT_COUNTRY_CODE):
	"""An international number without "+" as WhatsApp wants it: 0770 123 4567, +964 770 123 4567,
	00964-770-123-4567 and ٠٧٧٠١٢٣٤٥٦٧ are all 9647701234567 (as the Odoo suite normalises them,
	with Arabic and Persian digits read as well). None when there are no digits."""
	digits = re.sub(r"\D", "", (phone or "").translate(ARABIC_DIGITS))
	if not digits:
		return None
	digits = digits.removeprefix("00")
	code = (country_code or DEFAULT_COUNTRY_CODE).lstrip("+")
	if digits.startswith("0"):
		digits = code + digits[1:]
	elif len(digits) <= 10 and not digits.startswith(code):
		digits = code + digits
	return digits


def settings():
	return frappe.get_cached_doc(SETTINGS)


def is_enabled():
	return bool(cint(frappe.db.get_single_value(SETTINGS, "whatsapp_enabled")))


def template_for(event):
	return frappe.db.get_value(
		"WhatsApp Template", {"event": event, "enabled": 1}, ["name", "body"], as_dict=True, order_by="creation asc"
	)


def hospital_name(company=None):
	company = company or frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
	return company or ""


def queue(event, patient, values, reference_doctype=None, reference_name=None, mobile=None, once=True):
	"""Queue the event's message for the patient. Returns the WhatsApp Message name, or None when
	WhatsApp is off, the event has no template, the patient has no mobile, or (with `once`) the
	same event was already queued for the same record."""
	if not is_enabled():
		return None
	template = template_for(event)
	if not template:
		return None
	mobile = mobile or frappe.db.get_value("Patient", patient, "mobile")
	phone = normalize_phone(mobile)
	if not phone:
		return None
	if once and reference_name and frappe.db.exists(
		"WhatsApp Message",
		{"event": event, "reference_doctype": reference_doctype, "reference_name": reference_name, "status": ("!=", "Cancelled")},
	):
		return None
	values = dict(values)
	values.setdefault("hospital", hospital_name())
	message = frappe.get_doc(
		{
			"doctype": "WhatsApp Message",
			"patient": patient,
			"mobile": phone,
			"event": event,
			"template": template.name,
			"body": render(template.body, values),
			"template_params": json.dumps([str(values.get(key) or "") for key in PARAMS], ensure_ascii=False),
			"reference_doctype": reference_doctype,
			"reference_name": reference_name,
			"status": "Waiting to Send",
		}
	)
	message.insert(ignore_permissions=True)
	return message.name


def build_request(message, conf=None):
	"""URL, headers and JSON body of the provider call for a message."""
	conf = conf or settings()
	token = conf.get_password("whatsapp_token", raise_exception=False)
	headers = {"Content-Type": "application/json"}
	if token:
		headers["Authorization"] = f"Bearer {token}"
	if (conf.whatsapp_provider or "Meta Cloud API") == "Meta Cloud API":
		base = (conf.whatsapp_api_url or DEFAULT_META_URL).rstrip("/")
		url = f"{base}/{conf.whatsapp_phone_number_id}/messages"
		meta_name, language = (None, None)
		if message.template:
			meta_name, language = frappe.db.get_value("WhatsApp Template", message.template, ["meta_template_name", "meta_language"])
		if meta_name:
			params = json.loads(message.template_params or "[]")
			payload = {
				"messaging_product": "whatsapp",
				"to": message.mobile,
				"type": "template",
				"template": {
					"name": meta_name,
					"language": {"code": language or "ar"},
					"components": [{"type": "body", "parameters": [{"type": "text", "text": str(p)} for p in params]}],
				},
			}
		else:
			payload = {"messaging_product": "whatsapp", "to": message.mobile, "type": "text", "text": {"body": message.body}}
	else:
		url = conf.whatsapp_api_url
		payload = {"to": message.mobile, "body": message.body}
	return url, headers, payload


def in_test_mode(conf=None):
	conf = conf or settings()
	return bool(cint(conf.whatsapp_test_mode)) or not conf.get_password("whatsapp_token", raise_exception=False) or not conf.whatsapp_api_url


def send(message_name):
	"""Send one queued or failed message now. Errors are kept on the message, never raised."""
	message = frappe.get_doc("WhatsApp Message", message_name)
	if message.status not in ("Waiting to Send", "Failed"):
		return message.status
	conf = settings()
	if in_test_mode(conf):
		message.db_set({"status": "Not Sent (Test Mode)", "error": _("Test mode: the message was not sent."), "sent_on": now_datetime()})
		return message.status
	url, headers, payload = build_request(message, conf)
	attempts = cint(message.attempts) + 1
	try:
		response = requests.post(url, json=payload, headers=headers, timeout=TIMEOUT)
		if response.status_code >= 300:
			raise ProviderError(f"HTTP {response.status_code}: {(response.text or '')[:500]}")
		provider_id = None
		try:
			data = response.json() or {}
			provider_id = (data.get("messages") or [{}])[0].get("id") or data.get("id")
		except ValueError:
			pass
		message.db_set({"status": "Sent", "attempts": attempts, "sent_on": now_datetime(), "error": None, "provider_message_id": provider_id})
	except Exception as e:  # noqa: BLE001 - any provider or network error is logged on the message and retried
		message.db_set({"status": "Failed", "attempts": attempts, "error": str(e)[:1000]})
	return message.status


def send_queue():
	"""Every five minutes: the queued messages, then the failed ones with retries left."""
	names = frappe.get_all("WhatsApp Message", filters={"status": "Waiting to Send"}, pluck="name", order_by="creation asc", limit=200)
	names += frappe.get_all(
		"WhatsApp Message",
		filters={"status": "Failed", "attempts": ("<", MAX_ATTEMPTS)},
		pluck="name",
		order_by="creation asc",
		limit=50,
	)
	for name in names:
		send(name)


# ---------------------------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------------------------


def appointment_values(appointment):
	when = appointment.get("appointment_datetime") or (
		f"{appointment.appointment_date} {appointment.appointment_time or ''}".strip()
	)
	return {
		"patient": appointment.patient_name or frappe.db.get_value("Patient", appointment.patient, "patient_name"),
		"doctor": appointment.get("practitioner_name") or "",
		"date": format_datetime(when, "yyyy-MM-dd HH:mm") if appointment.get("appointment_time") else str(appointment.appointment_date),
		"reference": appointment.name,
		"hospital": hospital_name(appointment.get("company")),
	}


def appointment_booked(doc, method=None):
	"""Patient Appointment.after_insert: the booking confirmation."""
	if doc.status in ("Cancelled", "Closed", "No Show", "Checked Out") or not doc.patient:
		return
	queue(APPOINTMENT_BOOKED, doc.patient, appointment_values(doc), doc.doctype, doc.name)


def send_appointment_reminders():
	"""Hourly: the reminder for each appointment starting within the hours set in Shifa Settings."""
	if not is_enabled():
		return
	hours = cint(frappe.db.get_single_value(SETTINGS, "whatsapp_reminder_hours")) or 24
	now = now_datetime()
	for name in frappe.get_all(
		"Patient Appointment",
		filters={
			"status": ("in", OPEN_APPOINTMENT),
			"shifa_whatsapp_reminded": 0,
			"appointment_datetime": ("between", [now, add_to_date(now, hours=hours)]),
		},
		pluck="name",
		limit=500,
	):
		doc = frappe.get_doc("Patient Appointment", name)
		queue(APPOINTMENT_REMINDER, doc.patient, appointment_values(doc), doc.doctype, doc.name)
		doc.db_set("shifa_whatsapp_reminded", 1, update_modified=False)


def lab_test_released(doc, method=None):
	"""Lab Test.on_submit: the result is released to the patient (as the portal shows it)."""
	if not doc.patient:
		return
	queue(
		LAB_RESULTS_READY,
		doc.patient,
		{
			"patient": doc.patient_name,
			"doctor": doc.get("practitioner_name") or "",
			"date": str(doc.get("result_date") or today()),
			"reference": doc.name,
			"hospital": hospital_name(doc.get("company")),
		},
		doc.doctype,
		doc.name,
	)


def diagnostic_report_approved(doc, method=None):
	"""Diagnostic Report.on_update: Marley's newer lab flow releases the results once approved."""
	if doc.get("status") != "Approved" or not doc.get("patient"):
		return
	queue(
		LAB_RESULTS_READY,
		doc.patient,
		{
			"patient": doc.get("patient_name"),
			"doctor": doc.get("practitioner_name") or "",
			"date": str(doc.get("reference_posting_date") or today()),
			"reference": doc.name,
			"hospital": hospital_name(doc.get("company")),
		},
		doc.doctype,
		doc.name,
	)


def inpatient_discharged(doc, method=None):
	"""Inpatient Record.on_update: the get-well message once the patient is discharged."""
	if doc.status != "Discharged" or not doc.patient:
		return
	queue(
		DISCHARGE,
		doc.patient,
		{
			"patient": doc.patient_name,
			"doctor": doc.get("primary_practitioner_name") or frappe.db.get_value("Healthcare Practitioner", doc.get("primary_practitioner"), "practitioner_name") or "",
			"date": format_datetime(doc.discharge_datetime, "yyyy-MM-dd HH:mm") if doc.get("discharge_datetime") else today(),
			"reference": doc.name,
			"hospital": hospital_name(doc.get("company")),
		},
		doc.doctype,
		doc.name,
	)


def send_vaccination_reminders():
	"""Daily: one message per child for the doses due within the days set in Shifa Settings."""
	if not is_enabled() or not frappe.db.exists("DocType", "Vaccination"):
		return
	days = cint(frappe.db.get_single_value(SETTINGS, "vaccination_reminder_days")) or 3
	start = getdate(today())
	doses = frappe.get_all(
		"Vaccination",
		filters={"status": "Scheduled", "whatsapp_reminded": 0, "due_date": ("between", [start, add_to_date(start, days=days)])},
		fields=["name", "patient", "patient_name", "vaccine", "due_date", "company", "mobile"],
		order_by="due_date asc",
	)
	by_patient = {}
	for dose in doses:
		by_patient.setdefault(dose.patient, []).append(dose)
	for patient, rows in by_patient.items():
		queue(
			VACCINATION_DUE,
			patient,
			{
				"patient": rows[0].patient_name,
				"doctor": "",
				"date": str(min(r.due_date for r in rows)),
				"reference": "، ".join(dict.fromkeys(r.vaccine for r in rows)),
				"hospital": hospital_name(rows[0].company),
			},
			"Vaccination",
			rows[0].name,
			mobile=frappe.db.get_value("Patient", patient, "mobile") or rows[0].mobile,
		)
		for r in rows:
			frappe.db.set_value("Vaccination", r.name, "whatsapp_reminded", 1, update_modified=False)


@frappe.whitelist(methods=["POST"])
def send_now(name: str) -> str:
	frappe.get_doc("WhatsApp Message", name).check_permission("write")
	return send(name)


@frappe.whitelist(methods=["POST"])
def cancel(name: str) -> None:
	doc = frappe.get_doc("WhatsApp Message", name)
	doc.check_permission("write")
	if doc.status in ("Waiting to Send", "Failed"):
		doc.db_set("status", "Cancelled")
