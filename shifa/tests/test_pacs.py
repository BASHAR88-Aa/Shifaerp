"""PACS and DICOM with every PACS call mocked, after the Odoo suite's radiology tests: accession
numbers and Study Instance UIDs on imaging orders, the HL7 ORM^O01 push, the Modality Worklist
feed, the QIDO-RS poll, reports filled as Preliminary from JSON and HL7 ORU^R01, and the viewer."""

import json
import re
from datetime import date, datetime
from unittest.mock import MagicMock, patch

import frappe
import requests
from frappe.tests import IntegrationTestCase
from frappe.utils import nowdate

from shifa.connect import hl7, pacs
from shifa.overrides.patient_encounter import setup_encounter_fields
from shifa.setup.integrations import setup_integrations
from shifa.setup.outpatient import APPOINTMENT_TYPES, setup_outpatient
from shifa.setup.radiology import EXAMS, setup_radiology
from shifa.tests.test_accounts import company, make_patient, make_practitioner

TOKEN = "radiology-token-for-tests"
POST = "shifa.connect.pacs.requests.post"
GET = "shifa.connect.pacs.requests.get"


def configure(**values):
	settings = frappe.get_single("Shifa Settings")
	settings.update(
		{
			"radiology_api_token": TOKEN,
			"hl7_order_url": "",
			"dicomweb_url": "",
			"dicom_uid_root": "",
			"pacs_viewer_url": "https://pacs.test/viewer?uid={study_uid}&acc={accession}",
			**values,
		}
	)
	settings.flags.ignore_mandatory = True
	settings.save(ignore_permissions=True)


class TestHL7AndUids(IntegrationTestCase):
	def test_default_uid_is_uuid_based(self):
		uid = hl7.study_uid()
		self.assertTrue(uid.startswith("2.25."))
		self.assertRegex(uid, r"^2\.25\.[1-9][0-9]*$")
		self.assertLessEqual(len(uid), 64)
		self.assertNotEqual(uid, hl7.study_uid())

	def test_uid_under_the_hospitals_root(self):
		root = "1.2.826.0.1.3680043.10.1234"
		uid = hl7.study_uid(root)
		self.assertTrue(uid.startswith(root + "."))
		self.assertLessEqual(len(uid), 64)
		self.assertTrue(hl7.UID_ROOT_PATTERN.match(uid))
		self.assertTrue(hl7.valid_uid_root(root))
		for bad in ("1.02.3", "abc", "1..2", "1.2."):
			self.assertFalse(hl7.valid_uid_root(bad), bad)

	def test_orm_and_oru(self):
		order = {
			"accession": "260000001",
			"study_uid": "2.25.123",
			"order_id": "HSR-00001",
			"patient_id": "F-7",
			"patient_name": "Imaging Patient",
			"birth_date": date(1980, 1, 2),
			"sex": "Female",
			"doctor_id": "DR-1",
			"doctor_name": "Referring Doctor",
			"scheduled": datetime(2026, 12, 15, 9, 30),
			"priority": "stat",
			"exam_code": "CT-HEAD",
			"exam_name": "CT Head",
			"modality": "CT",
			"clinical_info": "Headache | vomiting",
		}
		message = hl7.build_orm(order)
		segments = hl7.parse_message(message)
		self.assertEqual(segments["MSH"][0][8], "ORM^O01")
		self.assertEqual(segments["PID"][0][3].split("^")[0], "F-7")
		self.assertEqual(segments["PID"][0][5], "Patient^Imaging")
		self.assertEqual(segments["PID"][0][8], "F")
		self.assertEqual(segments["OBR"][0][3], "260000001")
		self.assertIn("2.25.123", segments["ZDS"][0][1])
		self.assertIn("Headache \\F\\ vomiting", message)
		self.assertTrue(segments["ORC"][0][7].endswith("^S"))
		self.assertEqual(hl7.parse_message(hl7.build_orm(order, control="CA"))["ORC"][0][1], "CA")

		oru = "\r".join(
			[
				"MSH|^~\\&|RIS|PACS|SHIFA_HMS|HOSPITAL|20261215||ORU^R01|1|P|2.3",
				"PID|1||F-7",
				"OBR|1||260000001|CT^CT Head|||||||||||||||||||||F|||||||drhassan",
				"OBX|1|TX|FIND^Findings||No bleed.~Normal ventricles.",
				"OBX|2|TX|IMP^Impression||Normal CT head.",
			]
		)
		parsed = hl7.parse_oru_report(oru)
		self.assertEqual(parsed["accession"], "260000001")
		self.assertTrue(parsed["final"])
		self.assertEqual(parsed["radiologist"], "drhassan")
		self.assertEqual(parsed["findings"], "<p>No bleed.</p><p>Normal ventricles.</p>")
		self.assertIn("Normal CT head", parsed["impression"])


class TestPacs(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_outpatient()
		setup_radiology()
		setup_encounter_fields()
		setup_integrations()
		frappe.db.set_single_value("Shifa Settings", "outpatient_pay_first", 0)
		cls.exam = EXAMS[0][0]  # chest X-ray, XR-CHEST

	def setUp(self):
		configure()

	def order(self):
		encounter = frappe.get_doc(
			{
				"doctype": "Patient Encounter",
				"patient": make_patient().name,
				"practitioner": make_practitioner().name,
				"appointment_type": APPOINTMENT_TYPES[0][0],
				"encounter_date": nowdate(),
				"company": company(),
				"shifa_imaging_prescription": [{"observation_template": self.exam}],
			}
		)
		encounter.insert(ignore_permissions=True)
		encounter.submit()
		name = frappe.db.get_value(
			"Lab Prescription", {"parent": encounter.name, "parentfield": "shifa_imaging_prescription"}, "service_request"
		)
		return frappe.get_doc("Service Request", name)

	def call(self, fn, token=TOKEN, body="", content_type="application/json", **kwargs):
		headers = {"Content-Type": content_type}
		if token:
			headers["Authorization"] = f"Bearer {token}"
		parsed = None
		try:
			parsed = json.loads(body) if body else None
		except ValueError:
			pass
		with patch("frappe.get_request_header", side_effect=lambda key, default=None: headers.get(key, default)), patch(
			"shifa.connect.pacs.raw_body", return_value=body
		), patch("shifa.connect.pacs.json_body", return_value=parsed):
			response = fn(**kwargs)
		frappe.set_user("Administrator")
		return response.status_code, json.loads(response.get_data(as_text=True))

	def test_order_gets_accession_uid_and_modality(self):
		order = self.order()
		self.assertRegex(order.shifa_accession_number, r"^\d{9}$")
		self.assertTrue(order.shifa_study_uid.startswith("2.25."))
		self.assertEqual(order.shifa_imaging_status, "Scheduled")
		self.assertNotEqual(self.order().shifa_accession_number, order.shifa_accession_number)
		item = pacs.worklist_item(order)
		self.assertEqual(item["Modality"], "DX")
		self.assertEqual(item["ScheduledStationAETitle"], "DX01")
		self.assertEqual(item["AccessionNumber"], order.shifa_accession_number)
		self.assertEqual(item["PatientSex"], "F")
		file_number = frappe.db.get_value("Patient", order.patient, "shifa_file_number")
		self.assertEqual(item["PatientID"], file_number or order.patient)

		configure(dicom_uid_root="1.2.826.0.1.3680043.10.77")
		self.assertTrue(self.order().shifa_study_uid.startswith("1.2.826.0.1.3680043.10.77."))
		self.assertRaises(frappe.ValidationError, configure, dicom_uid_root="1.02.x")

	def test_hl7_push_and_resend(self):
		configure(hl7_order_url="http://mirth.test/hl7")
		with patch(POST) as post:
			post.return_value.raise_for_status.return_value = None
			order = self.order()
		self.assertEqual(post.call_count, 1)
		self.assertEqual(post.call_args.args[0], "http://mirth.test/hl7")
		message = post.call_args.kwargs["data"].decode()
		self.assertIn("ORM^O01", message)
		self.assertIn(order.shifa_accession_number, message)
		self.assertEqual(frappe.db.get_value("Service Request", order.name, "shifa_hl7_status"), "Sent")

		with patch(POST, side_effect=requests.exceptions.ConnectionError("down")):
			failed = self.order()
		self.assertEqual(frappe.db.get_value("Service Request", failed.name, "shifa_hl7_status"), "Send Failed")
		with patch(POST) as post:
			pacs.resend_failed_orders()
		self.assertIn(failed.shifa_accession_number, post.call_args.kwargs["data"].decode())
		self.assertEqual(frappe.db.get_value("Service Request", failed.name, "shifa_hl7_status"), "Sent")

	def test_worklist_feed(self):
		order = self.order()
		self.assertEqual(self.call(pacs.worklist, "wrong")[0], 401)
		self.assertEqual(self.call(pacs.worklist, None)[0], 401)
		status, items = self.call(pacs.worklist, modality="DX")
		self.assertEqual(status, 200)
		self.assertIn(order.shifa_accession_number, [i["AccessionNumber"] for i in items])
		status, items = self.call(pacs.worklist, modality="CT")
		self.assertNotIn(order.shifa_accession_number, [i["AccessionNumber"] for i in items])
		status, items = self.call(pacs.worklist, ae_title="DX01", date=nowdate())
		self.assertIn(order.shifa_accession_number, [i["AccessionNumber"] for i in items])

		# acquired: off the worklist
		status, body = self.call(
			pacs.study_event, body=json.dumps({"accession": order.shifa_accession_number, "event": "acquired", "image_count": 7})
		)
		self.assertEqual((status, body["state"]), (200, "Images Acquired"))
		self.assertEqual(frappe.db.get_value("Service Request", order.name, "shifa_image_count"), 7)
		status, items = self.call(pacs.worklist, modality="DX")
		self.assertNotIn(order.shifa_accession_number, [i["AccessionNumber"] for i in items])
		self.assertEqual(self.call(pacs.study_event, body=json.dumps({"accession": "000", "event": "arrived"}))[0], 404)

	def test_qido_poll(self):
		order = self.order()
		configure(dicomweb_url="http://orthanc.test/dicom-web", dicomweb_user="u", dicomweb_password="p")
		answer = MagicMock(status_code=200)
		answer.json.return_value = [{"0020000D": {"vr": "UI", "Value": ["1.2.3.4.5"]}, "00201208": {"vr": "IS", "Value": [42]}}]
		with patch(GET, return_value=answer) as get:
			self.assertEqual(pacs.query_pacs([order.name]), 1)
		self.assertEqual(get.call_args.args[0], "http://orthanc.test/dicom-web/studies")
		self.assertEqual(get.call_args.kwargs["params"]["AccessionNumber"], order.shifa_accession_number)
		self.assertEqual(get.call_args.kwargs["auth"], ("u", "p"))
		values = frappe.db.get_value("Service Request", order.name, ["shifa_imaging_status", "shifa_study_uid", "shifa_image_count"])
		self.assertEqual(values, ("Images Acquired", "1.2.3.4.5", 42))
		url = pacs.viewer_url(order.name)
		self.assertEqual(url, f"https://pacs.test/viewer?uid=1.2.3.4.5&acc={order.shifa_accession_number}")

		other = self.order()
		with patch(GET, return_value=MagicMock(status_code=204)):
			self.assertEqual(pacs.query_pacs([other.name]), 0)
		self.assertEqual(frappe.db.get_value("Service Request", other.name, "shifa_imaging_status"), "Scheduled")

	def test_reports_fill_a_preliminary_observation(self):
		order = self.order()
		self.assertEqual(self.call(pacs.report, "bad", body="{}")[0], 401)
		status, body = self.call(
			pacs.report,
			body=json.dumps(
				{"accession": order.shifa_accession_number, "findings": "<p>Clear lungs.</p>", "impression": "<p>Normal.</p>", "final": True, "radiologist": "dr.hassan"}
			),
		)
		self.assertEqual(status, 200, body)
		observation = frappe.get_doc("Observation", body["observation"])
		self.assertEqual(observation.service_request, order.name)
		self.assertEqual(observation.status, "Preliminary", "the radiologist approves it in Shifa")
		self.assertEqual(observation.docstatus, 0)
		self.assertIn("Clear lungs", observation.result)
		self.assertIn("Normal.", observation.result_interpretation)
		self.assertIn("dr.hassan", observation.note)
		self.assertEqual(frappe.db.get_value("Service Request", order.name, "shifa_imaging_status"), "Preliminary Report")

		second = self.order()
		oru = "\r".join(
			[
				"MSH|^~\\&|RIS|PACS|SHIFA_HMS|HOSPITAL|20261215||ORU^R01|C9|P|2.3",
				"PID|1||SOMEONE-ELSE",
				"OBR|1||%s|XR^Chest|||||||||||||||||||||P" % second.shifa_accession_number,
				"OBX|1|TX|FIND^Findings||Small effusion.",
				"OBX|2|TX|IMP^Impression||Left pleural effusion.",
			]
		)
		status, body = self.call(pacs.report, body=oru, content_type="application/hl7-v2")
		self.assertEqual(status, 200, body)
		self.assertIn("MSA|AA|C9", body["ack"])
		observation = frappe.get_doc("Observation", body["observation"])
		self.assertEqual((observation.service_request, observation.patient), (second.name, second.patient))
		self.assertIn("Left pleural effusion", observation.result_interpretation)
		self.assertEqual(self.call(pacs.report, body=oru.replace(second.shifa_accession_number, "999"), content_type="text/plain")[0], 404)

	def test_cancelled_order_leaves_the_worklist(self):
		configure(hl7_order_url="http://mirth.test/hl7")
		with patch(POST):
			order = self.order()
		order.reload()
		with patch(POST) as post:
			order.cancel()
		self.assertEqual(frappe.db.get_value("Service Request", order.name, "shifa_imaging_status"), "Cancelled")
		self.assertEqual(hl7.parse_message(post.call_args.kwargs["data"].decode())["ORC"][0][1], "CA")
