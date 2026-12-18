import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, now_datetime

from shifa.emergency_room.triage import (
	LAMA,
	REFERRED,
	esi_label,
	set_disposition,
	suggest_esi_level,
	triage_level_for,
)
from shifa.setup.emergency import setup_emergency
from shifa.shifa.report.emergency_times.emergency_times import execute as emergency_times
from shifa.shifa.report.medico_legal_register.medico_legal_register import execute as medico_legal_register
from shifa.tests.test_accounts import make_patient, make_practitioner


def company():
	return frappe.db.get_value("Company", {}, "name")


def record(**values):
	return frappe.get_doc(
		{
			"doctype": "Emergency Record",
			"patient": make_patient().name,
			"company": company(),
			"arrival_datetime": add_to_date(now_datetime(), hours=-1),
			"arrival_mode": "Ambulance",
			"chief_complaint": "ألم صدر",
			**values,
		}
	).insert(ignore_permissions=True)


class TestEmergencyTriage(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_emergency()

	def test_esi_suggestion_as_in_odoo(self):
		# the Odoo module's own test cases
		self.assertEqual(suggest_esi_level(spo2=82, pulse=130), 1)
		self.assertEqual(suggest_esi_level(spo2=98, pulse=80, sbp=120, rr=16), 4)
		self.assertEqual(suggest_esi_level(pulse=110, sbp=125, rr=18, spo2=97), 3)
		self.assertIsNone(suggest_esi_level())
		# decision points: GCS 8, SBP < 90, pain 8, fever 38.5, only GCS 15 suggests nothing
		self.assertEqual(suggest_esi_level(gcs=8, sbp=120), 1)
		self.assertEqual(suggest_esi_level(gcs=13, sbp=120), 2)
		self.assertEqual(suggest_esi_level(sbp=85), 2)
		self.assertEqual(suggest_esi_level(sbp=120, pain="8"), 2)
		self.assertEqual(suggest_esi_level(sbp=120, temperature=40), 2)
		self.assertEqual(suggest_esi_level(sbp=120, temperature=38.5), 3)
		self.assertEqual(suggest_esi_level(sbp=120, rr=36), 1)
		self.assertIsNone(suggest_esi_level(gcs=15))
		self.assertEqual(esi_label(1), "1 - Resuscitation")

	def test_record_takes_the_suggestion_and_staff_override(self):
		doc = record(shifa_spo2=82, shifa_pulse=130)
		self.assertEqual(doc.shifa_suggested_esi, "1 - Resuscitation")
		self.assertEqual(doc.shifa_esi_level, "1 - Resuscitation")
		self.assertEqual(doc.triage_level, triage_level_for(1))
		self.assertEqual(doc.status, "Triaged")
		self.assertTrue(doc.triage_datetime)
		comments = frappe.get_all("Comment", filters={"reference_doctype": doc.doctype, "reference_name": doc.name, "comment_type": "Comment"}, pluck="content")
		self.assertTrue(any("1 - Resuscitation" in c or frappe._("1 - Resuscitation") in c for c in comments))

		# the staff decide a different level; the suggestion stays as the vitals say
		doc.shifa_esi_level = "3 - Urgent"
		doc.save(ignore_permissions=True)
		self.assertEqual(doc.shifa_esi_level, "3 - Urgent")
		self.assertEqual(doc.shifa_suggested_esi, "1 - Resuscitation")
		self.assertEqual(doc.triage_level, triage_level_for(3))

	def test_medico_legal_case_and_register(self):
		doc = record(shifa_case_type="Road Traffic Accident", shifa_police_station="مركز شرطة الكرادة")
		self.assertTrue(doc.shifa_medico_legal)
		# a medical case is not medico-legal unless staff tick it
		self.assertFalse(record(shifa_case_type="Medical").shifa_medico_legal)
		# staff can untick it once set
		doc.shifa_medico_legal = 0
		doc.save(ignore_permissions=True)
		self.assertFalse(doc.shifa_medico_legal)
		doc.shifa_medico_legal = 1
		doc.shifa_police_report_number = "2026/551"
		doc.shifa_police_notified_at = now_datetime()
		doc.save(ignore_permissions=True)

		missing = record(shifa_case_type="Assault")
		_c, rows, _m, _chart, summary = medico_legal_register({"company": company()})
		names = {r.name: r for r in rows}
		self.assertIn(doc.name, names)
		self.assertIn(missing.name, names)
		self.assertEqual(names[doc.name].police_report_number, "2026/551")
		totals = {s["label"]: s["value"] for s in summary}
		self.assertGreaterEqual(totals[frappe._("Without Police Report No.")], 1)

	def test_dispositions_and_door_to_doctor(self):
		options = frappe.get_meta("Emergency Record").get_field("disposition").options.split("\n")
		for value in ("Discharged", "Admitted", "Transferred", REFERRED, LAMA, "Deceased"):
			self.assertIn(value, options)

		doc = record()
		self.assertFalse(doc.shifa_doctor_seen_at)
		doc.attending_practitioner = make_practitioner().name
		doc.save(ignore_permissions=True)
		self.assertTrue(doc.shifa_doctor_seen_at)
		doc.db_set("shifa_doctor_seen_at", add_to_date(doc.arrival_datetime, minutes=25))

		doc.reload()
		doc.invoiced = 1  # billed, so clearance lets the patient go
		doc.disposition = "Transferred"
		doc.status = "Closed"
		self.assertRaises(frappe.ValidationError, doc.save, ignore_permissions=True)
		doc.reload()
		doc.update({"invoiced": 1, "disposition": "Transferred", "status": "Closed", "shifa_transfer_facility": "مستشفى اليرموك"})
		doc.save(ignore_permissions=True)

		_c, rows, *_rest = emergency_times({"company": company()})
		self.assertEqual({r.name: r for r in rows}[doc.name].to_doctor, 25)

	def test_disposition_button_takes_shifa_values_and_the_receiving_facility(self):
		# Healthcare's own dialog only offers five values and cannot ask where a transfer goes.
		doc = record()
		doc.db_set("invoiced", 1)
		self.assertRaises(frappe.ValidationError, set_disposition, doc.name, "Transferred")
		set_disposition(doc.name, "Transferred", "بحاجة قسطرة", "مستشفى اليرموك")
		doc.reload()
		self.assertEqual((doc.status, doc.disposition, doc.shifa_transfer_facility), ("Closed", "Transferred", "مستشفى اليرموك"))

		doc = record()
		doc.db_set("invoiced", 1)
		set_disposition(doc.name, LAMA)
		self.assertEqual(frappe.db.get_value("Emergency Record", doc.name, "disposition"), LAMA)
		self.assertRaises(frappe.ValidationError, set_disposition, record().name, "Escaped")
