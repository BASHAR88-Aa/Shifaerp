"""WhatsApp notices: Iraqi numbers, the queue with the Meta Cloud API and an HTTP gateway (every call
mocked), test mode, retries, and the events (booking, reminder, lab results, discharge, vaccination),
with the Odoo suite's test values."""

import json
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_to_date, now_datetime, nowdate

from shifa.connect import whatsapp
from shifa.connect.whatsapp import normalize_phone, send, send_queue
from shifa.setup.connect import setup_connections
from shifa.setup.outpatient import APPOINTMENT_TYPES, setup_outpatient
from shifa.tests.test_portal import company, make_patient, random_mobile

POST = "shifa.connect.whatsapp.requests.post"


def response(data, status=200):
	r = MagicMock(status_code=status, text=json.dumps(data))
	r.json.return_value = data
	return r


def configure(**values):
	settings = frappe.get_single("Shifa Settings")
	settings.update(
		{
			"whatsapp_enabled": 1,
			"whatsapp_test_mode": 0,
			"whatsapp_provider": "Meta Cloud API",
			"whatsapp_api_url": "https://graph.example/v21.0",
			"whatsapp_phone_number_id": "123",
			"whatsapp_token": "TOKEN",
			"whatsapp_reminder_hours": 24,
			"vaccination_reminder_days": 3,
			**values,
		}
	)
	settings.flags.ignore_mandatory = True
	settings.save(ignore_permissions=True)


def messages(reference_name, event=None):
	filters = {"reference_name": reference_name}
	if event:
		filters["event"] = event
	return frappe.get_all("WhatsApp Message", filters=filters, fields=["*"], order_by="creation asc")


def bare(doctype, patient, **values):
	"""A record as the event hook sees it, stored as it is (the lab and ward flows are tested elsewhere)."""
	doc = frappe.get_doc(
		{"doctype": doctype, "name": f"T-{frappe.generate_hash(length=8)}", "patient": patient.name,
		 "patient_name": patient.patient_name, "company": company(), **values}
	)
	doc.db_insert()
	return doc


class TestWhatsApp(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_outpatient()
		setup_connections()
		cls.practitioner = frappe.get_doc(
			{"doctype": "Healthcare Practitioner", "first_name": f"د. واتساب {frappe.generate_hash(length=4)}"}
		).insert(ignore_permissions=True)

	def setUp(self):
		configure()

	slot = 0

	def book(self, patient, when=None):
		# each booking at its own time: the same doctor cannot have two at once
		TestWhatsApp.slot += 1
		when = add_to_date(when or add_days(now_datetime(), 3), minutes=20 * TestWhatsApp.slot)
		appointment = frappe.get_doc(
			{
				"doctype": "Patient Appointment",
				"patient": patient.name,
				"practitioner": self.practitioner.name,
				"appointment_type": APPOINTMENT_TYPES[0][0],
				"appointment_date": when.date(),
				"appointment_time": when.strftime("%H:%M:00"),
				"duration": 15,
				"company": company(),
			}
		)
		appointment.flags.ignore_mandatory = True
		return appointment.insert(ignore_permissions=True)

	def test_iraqi_numbers(self):
		for typed in ("0770 123 4567", "+964 770 123 4567", "00964-770-123-4567", "٠٧٧٠١٢٣٤٥٦٧", "7701234567", "9647701234567"):
			self.assertEqual(normalize_phone(typed), "9647701234567", typed)
		self.assertIsNone(normalize_phone(""))
		self.assertIsNone(normalize_phone(None))

	def test_booking_queued_and_sent_by_meta_template(self):
		patient = make_patient("0770 123 4567")
		appointment = self.book(patient)
		[msg] = messages(appointment.name)
		self.assertEqual(msg.event, whatsapp.APPOINTMENT_BOOKED)
		self.assertEqual(msg.mobile, "9647701234567")
		self.assertEqual(msg.status, "Waiting to Send")
		self.assertIn(patient.patient_name, msg.body)
		self.assertIn(appointment.name, msg.body)
		self.assertIn(self.practitioner.practitioner_name, msg.body)
		self.assertIn(company(), msg.body)
		self.assertNotIn("{", msg.body)

		with patch(POST, return_value=response({"messages": [{"id": "wamid.1"}]})) as post:
			send_queue()
		doc = frappe.get_doc("WhatsApp Message", msg.name)
		self.assertEqual(doc.status, "Sent")
		self.assertEqual(doc.provider_message_id, "wamid.1")
		url, kwargs = post.call_args[0][0], post.call_args[1]
		self.assertEqual(url, "https://graph.example/v21.0/123/messages")
		self.assertEqual(kwargs["headers"]["Authorization"], "Bearer TOKEN")
		payload = kwargs["json"]
		self.assertEqual(payload["type"], "template")
		self.assertEqual(payload["to"], "9647701234567")
		self.assertEqual(payload["template"]["name"], "appointment_confirmed")
		self.assertEqual(payload["template"]["language"]["code"], "ar")
		params = [p["text"] for p in payload["template"]["components"][0]["parameters"]]
		self.assertEqual(params[0], patient.patient_name)
		self.assertEqual(params[3], appointment.name)

	def test_failure_retry_and_give_up(self):
		patient = make_patient(random_mobile())
		appointment = self.book(patient)
		[msg] = messages(appointment.name)
		with patch(POST, side_effect=ConnectionError("offline")):
			send_queue()
		doc = frappe.get_doc("WhatsApp Message", msg.name)
		self.assertEqual(doc.status, "Failed")
		self.assertIn("offline", doc.error)
		self.assertEqual(doc.attempts, 1)
		with patch(POST, return_value=response({"error": "bad"}, 400)):
			send_queue()
			send_queue()
		doc.reload()
		self.assertEqual(doc.status, "Failed")
		self.assertEqual(doc.attempts, 3)
		self.assertIn("HTTP 400", doc.error)
		with patch(POST) as post:
			send_queue()
		post.assert_not_called()  # three attempts: no more retries

	def test_test_mode_sends_nothing(self):
		configure(whatsapp_test_mode=1)
		patient = make_patient(random_mobile())
		appointment = self.book(patient)
		[msg] = messages(appointment.name)
		with patch(POST) as post:
			send(msg.name)
		post.assert_not_called()
		self.assertEqual(frappe.db.get_value("WhatsApp Message", msg.name, "status"), "Not Sent (Test Mode)")

	def test_generic_gateway_and_plain_text(self):
		configure(whatsapp_provider="HTTP Gateway", whatsapp_api_url="https://gw.example/send")
		patient = make_patient("07801112233")
		appointment = self.book(patient)
		[msg] = messages(appointment.name)
		with patch(POST, return_value=response({"id": "gw-1"})) as post:
			send(msg.name)
		self.assertEqual(post.call_args[0][0], "https://gw.example/send")
		self.assertEqual(post.call_args[1]["json"], {"to": "9647801112233", "body": msg.body})
		self.assertEqual(frappe.db.get_value("WhatsApp Message", msg.name, "provider_message_id"), "gw-1")

	def test_disabled_or_no_mobile(self):
		configure(whatsapp_enabled=0)
		self.assertFalse(messages(self.book(make_patient(random_mobile())).name))
		configure()
		self.assertFalse(messages(self.book(make_patient()).name))

	def test_reminder_once(self):
		patient = make_patient(random_mobile())
		soon = self.book(patient, add_to_date(now_datetime(), hours=2))
		later = self.book(make_patient(random_mobile()), add_days(now_datetime(), 5))
		whatsapp.send_appointment_reminders()
		whatsapp.send_appointment_reminders()
		self.assertEqual(len(messages(soon.name, whatsapp.APPOINTMENT_REMINDER)), 1)
		self.assertFalse(messages(later.name, whatsapp.APPOINTMENT_REMINDER))
		self.assertTrue(frappe.db.get_value("Patient Appointment", soon.name, "shifa_whatsapp_reminded"))

	def test_lab_results_and_discharge_once(self):
		patient = make_patient(random_mobile())
		lab = bare("Lab Test", patient, practitioner_name="أحمد", result_date=nowdate())
		whatsapp.lab_test_released(lab)
		whatsapp.lab_test_released(lab)
		[msg] = messages(lab.name)
		self.assertEqual(msg.event, whatsapp.LAB_RESULTS_READY)
		self.assertIn(lab.name, msg.body)
		stay = bare("Inpatient Record", patient, status="Admitted")
		whatsapp.inpatient_discharged(stay)
		self.assertFalse(messages(stay.name))
		stay.status = "Discharged"
		stay.discharge_datetime = now_datetime()
		whatsapp.inpatient_discharged(stay)
		whatsapp.inpatient_discharged(stay)
		[msg] = messages(stay.name)
		self.assertTrue(msg.body.startswith("الحمد لله على السلامة"))

	def test_vaccination_due(self):
		from shifa.setup.specialty import VACCINES, setup_specialty_clinics

		setup_specialty_clinics()
		child = make_patient(random_mobile())
		doses = []
		for key, days in (("bcg", 2), ("mmr", 2), ("flu", 20)):
			doses.append(
				frappe.get_doc(
					{
						"doctype": "Vaccination",
						"patient": child.name,
						"vaccine": VACCINES[key][0],
						"due_date": add_days(nowdate(), days),
						"status": "Scheduled",
						"company": company(),
					}
				).insert(ignore_permissions=True)
			)
		whatsapp.send_vaccination_reminders()
		whatsapp.send_vaccination_reminders()
		sent = frappe.get_all("WhatsApp Message", filters={"patient": child.name, "event": whatsapp.VACCINATION_DUE}, fields=["body"])
		self.assertEqual(len(sent), 1)
		self.assertIn(VACCINES["bcg"][0], sent[0].body)
		self.assertIn(VACCINES["mmr"][0], sent[0].body)
		self.assertNotIn(VACCINES["flu"][0], sent[0].body)
		self.assertTrue(frappe.db.get_value("Vaccination", doses[0].name, "whatsapp_reminded"))
		self.assertFalse(frappe.db.get_value("Vaccination", doses[2].name, "whatsapp_reminded"))

	def test_template_render(self):
		self.assertEqual(whatsapp.render("{patient} {unknown}", {"patient": "علي"}), "علي {unknown}")
