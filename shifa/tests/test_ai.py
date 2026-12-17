"""The AI assistant with Claude mocked: what is sent (and what is never sent), the case summary,
the differential diagnosis the doctor picks from, the discharge summary draft, the usage log and
the refusals."""

import json
import random
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import nowdate

from shifa.connect import ai
from shifa.setup.integrations import setup_integrations
from shifa.tests.test_accounts import company, make_practitioner
from shifa.tests.test_consent import make_encounter

CALL = "shifa.connect.ai.call_api"
USAGE = {"input_tokens": 1200, "output_tokens": 300, "model": "claude-opus-5-5", "request_id": "req_test_1"}
SUMMARY = {
	"summary": "حمى وسعال منذ ثلاثة أيام.",
	"key_findings": ["حرارة 39"],
	"red_flags": ["تشبع الأوكسجين 91%"],
	"next_steps": ["صورة صدر"],
	"missing_information": ["تحليل الدم"],
}


def configure(**values):
	settings = frappe.get_single("Shifa Settings")
	settings.update({"ai_enabled": 1, "ai_anonymize": 1, "ai_model": "claude-opus-5-5", **values})
	settings.flags.ignore_mandatory = True
	settings.save(ignore_permissions=True)


def logs(doc):
	return frappe.get_all(
		"AI Usage Log",
		filters={"reference_doctype": doc.doctype, "reference_name": doc.name},
		fields=["feature", "call_status", "input_tokens", "output_tokens", "model", "request_id", "error"],
		order_by="creation asc",
	)


class TestAnonymization(IntegrationTestCase):
	def test_scrub_free_text(self):
		values = ["07701234567", "199012345678", "F-000123", "حي الجهاد", "شارع 14"]
		names = ["زينب علي الكاظمي", "فاطمة"]
		text = (
			"المريضة زينب الكاظمي (والدتها فاطمة) اتصلت من 0770 123 4567 ومن +964 770-123-4567، "
			"رقم الهوية ١٩٩٠١٢٣٤٥٦٧٨ والملف F-000123، تسكن حي الجهاد. "
			"لزينب ابن رقمه 07811112222 وهوية أخرى 200011112222. حرارة 39 منذ 2026-12-01، ضغط 120/80."
		)
		out = ai.scrub(text, values, names)
		for leaked in ("زينب", "الكاظمي", "فاطمة", "1234567", "199012345678", "F-000123", "الجهاد", "07811112222", "200011112222"):
			self.assertNotIn(leaked, out)
		# clinical numbers and dates stay
		for kept in ("حرارة 39", "2026-12-01", "120/80", "المريضة"):
			self.assertIn(kept, out)

	def test_short_or_empty_values_do_not_eat_text(self):
		self.assertEqual(ai.scrub("", ["x"]), "")
		self.assertEqual(ai.scrub("ضغط 12 ونبض 80", ["12", "a"], ["علي بن"]), "ضغط 12 ونبض 80")


class TestAIAssistant(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_integrations()
		cls.practitioner = make_practitioner()

	def setUp(self):
		configure()
		self.national_id = str(random.randint(10**11, 10**12 - 1))
		self.patient = frappe.get_doc(
			{
				"doctype": "Patient",
				"first_name": "زينب",
				"last_name": f"الكاظمي{frappe.generate_hash(length=3)}",
				"sex": "Female",
				"dob": "1990-05-01",
				"mobile": "07701234567",
				"shifa_national_id": self.national_id,
				"shifa_mother_name": "خديجة حسن",
			}
		).insert(ignore_permissions=True)
		frappe.get_doc(
			{
				"doctype": "Address",
				"address_title": self.patient.name,
				"address_type": "Personal",
				"address_line1": "حي القادسية، زقاق 7",
				"city": "النجف",
				"country": frappe.db.get_value("Country", {"name": ("in", ["Iraq", "العراق"])}) or frappe.db.get_value("Country", {}),
				"links": [{"link_doctype": "Patient", "link_name": self.patient.name}],
			}
		).insert(ignore_permissions=True)
		self.encounter = make_encounter(self.patient, self.practitioner)
		self.encounter.append("symptoms", {"complaint": self.complaint()})
		self.encounter.encounter_comment = (
			f"<p>زينب تشكو من حمى. هاتف أخيها 0770 123 4567، هويتها {self.national_id}، "
			f"الملف {self.patient.shifa_file_number}، من حي القادسية. حرارة 39.</p>"
		)
		self.encounter.save(ignore_permissions=True)

	def complaint(self):
		name = "حمى"
		if not frappe.db.exists("Complaint", name):
			frappe.get_doc({"doctype": "Complaint", "complaints": name}).insert(ignore_permissions=True)
		return name

	def test_case_summary_sends_no_identifiers_and_is_logged(self):
		with patch(CALL, return_value=(SUMMARY, USAGE)) as call:
			html = ai.case_summary(self.encounter.name)
		system, prompt, schema = call.call_args.args
		self.assertIs(schema, ai.SUMMARY_SCHEMA)
		self.assertIn("Arabic", system)
		self.assertIn("حرارة 39", prompt)
		self.assertIn("حمى", prompt)
		for leaked in ("زينب", self.patient.last_name, "خديجة", "1234567", self.national_id, "القادسية", self.patient.name):
			self.assertNotIn(leaked, prompt)
		if self.patient.shifa_file_number:
			self.assertNotIn(self.patient.shifa_file_number, prompt)
		self.assertIn("تشبع الأوكسجين 91%", html)
		self.assertIn("text-danger", html)
		self.assertEqual(frappe.db.get_value("Patient Encounter", self.encounter.name, "shifa_ai_summary"), html)
		(entry,) = logs(self.encounter)
		self.assertEqual(
			(entry.feature, entry.call_status, entry.input_tokens, entry.output_tokens, entry.request_id),
			(ai.CASE_SUMMARY, "Success", 1200, 300, "req_test_1"),
		)

	def test_name_is_sent_when_anonymizing_is_off(self):
		configure(ai_anonymize=0)
		with patch(CALL, return_value=(SUMMARY, USAGE)) as call:
			ai.case_summary(self.encounter.name)
		self.assertIn("زينب", call.call_args.args[1])

	def test_differential_diagnosis_then_doctor_adds_picks(self):
		existing = "ذات الرئة غير المحددة (J18.9)"
		if not frappe.db.exists("Diagnosis", existing):
			frappe.get_doc({"doctype": "Diagnosis", "diagnosis": existing}).insert(ignore_permissions=True)
		answer = {
			"diagnoses": [
				{"icd10_code": "j18.9", "name": "Pneumonia", "likelihood": "high", "reasoning": "حمى وسعال"},
				{"icd10_code": "J06.9", "name": "التهاب المجاري التنفسية العليا الحاد", "likelihood": "medium", "reasoning": "-"},
				{"icd10_code": "not a code", "name": "شيء", "likelihood": "certain", "reasoning": "-"},
			],
			"missing_information": ["صورة الصدر"],
		}
		with patch(CALL, return_value=(answer, USAGE)) as call:
			result = ai.suggest_diagnoses(self.encounter.name)
		self.assertIs(call.call_args.args[2], ai.DIAGNOSIS_SCHEMA)
		first, second, third = result["suggestions"]
		self.assertEqual((first["code"], first["diagnosis"]), ("J18.9", existing))
		self.assertIsNone(second["diagnosis"])
		self.assertEqual(third["likelihood"], "low")
		self.assertEqual(result["missing_information"], ["صورة الصدر"])
		self.assertTrue(result["note"])

		added = ai.add_diagnoses(self.encounter.name, json.dumps(result["suggestions"]))
		new = "التهاب المجاري التنفسية العليا الحاد (J06.9)"
		self.assertEqual(added, [existing, new])  # the invalid code is skipped
		self.encounter.reload()
		self.assertEqual([row.diagnosis for row in self.encounter.diagnosis], [existing, new])
		self.assertTrue(frappe.db.exists("Comment", {"reference_name": self.encounter.name, "content": ("like", "%J06.9%")}))
		# picking them again adds nothing
		self.assertRaises(frappe.ValidationError, ai.add_diagnoses, self.encounter.name, json.dumps(result["suggestions"][:2]))
		self.assertEqual(logs(self.encounter)[0].feature, ai.DIFFERENTIAL)

	def test_diagnoses_need_complaints_or_notes(self):
		self.encounter.symptoms = []
		self.encounter.encounter_comment = ""
		self.encounter.save(ignore_permissions=True)
		with patch(CALL) as call:
			self.assertRaises(frappe.ValidationError, ai.suggest_diagnoses, self.encounter.name)
		call.assert_not_called()

	def test_discharge_summary_draft(self):
		record = frappe.get_doc(
			{"doctype": "Inpatient Record", "patient": self.patient.name, "company": company(), "scheduled_date": nowdate(), "expected_length_of_stay": 2}
		).insert(ignore_permissions=True)
		with patch(CALL, return_value=(SUMMARY, USAGE)) as call:
			html = ai.discharge_summary(record.name)
		self.assertNotIn("زينب", call.call_args.args[1])
		self.assertIn("ADMISSION", call.call_args.args[1])
		self.assertEqual(frappe.db.get_value("Inpatient Record", record.name, "discharge_note"), html)
		# a written note is kept unless the doctor chooses to replace it
		with patch(CALL, return_value=(SUMMARY, USAGE)) as call:
			self.assertRaises(frappe.ValidationError, ai.discharge_summary, record.name)
			call.assert_not_called()
			ai.discharge_summary(record.name, replace=1)
		self.assertEqual([entry.feature for entry in logs(record)], [ai.DISCHARGE, ai.DISCHARGE])

	def test_failure_is_logged(self):
		with patch(CALL, side_effect=ConnectionError("network down")):
			self.assertRaises(frappe.ValidationError, ai.case_summary, self.encounter.name)
		(entry,) = logs(self.encounter)
		self.assertEqual(entry.call_status, "Failed")
		self.assertIn("network down", entry.error)

	def test_disabled_assistant_refuses(self):
		configure(ai_enabled=0)
		with patch(CALL) as call:
			self.assertRaises(ai.AIError, ai.case_summary, self.encounter.name)
		call.assert_not_called()
		self.assertFalse(logs(self.encounter))

	def test_only_doctors(self):
		user = frappe.get_doc(
			{"doctype": "User", "email": f"cashier-{frappe.generate_hash(length=6)}@example.com", "first_name": "Cashier", "send_welcome_email": 0}
		).insert(ignore_permissions=True)
		frappe.set_user(user.name)
		try:
			self.assertRaises(frappe.PermissionError, ai.check_allowed)
		finally:
			frappe.set_user("Administrator")

	def test_call_api_uses_the_sdk_with_fallbacks(self):
		block = MagicMock(type="text", text=json.dumps(SUMMARY))
		response = MagicMock(stop_reason="end_turn", content=[block], model="claude-opus-5-5", id="msg_1")
		response.usage.input_tokens, response.usage.output_tokens = 10, 20
		response._request_id = "req_2"
		with patch("anthropic.Anthropic") as client:
			client.return_value.beta.messages.create.return_value = response
			data, usage = ai.call_api("system", "prompt", ai.SUMMARY_SCHEMA)
		kwargs = client.return_value.beta.messages.create.call_args.kwargs
		self.assertEqual(kwargs["model"], "claude-opus-5-5")
		self.assertEqual(kwargs["fallbacks"], "default")
		self.assertEqual(kwargs["output_config"]["format"]["schema"], ai.SUMMARY_SCHEMA)
		self.assertEqual(data, SUMMARY)
		self.assertEqual((usage["input_tokens"], usage["output_tokens"], usage["request_id"]), (10, 20, "req_2"))

		response.stop_reason = "refusal"
		with patch("anthropic.Anthropic") as client:
			client.return_value.beta.messages.create.return_value = response
			self.assertRaises(ai.AIError, ai.call_api, "system", "prompt", ai.SUMMARY_SCHEMA)
