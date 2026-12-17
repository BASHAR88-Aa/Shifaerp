"""Laboratory analyzers, with the Odoo suite's sample messages: ASTM frames and checksums, the
H/P/O/R/Q/L records, HL7 ORU^R01 and its ACK, unit conversion; results written into the sample's
Lab Test (left as a draft for the technician), unmatched messages processed again, the host query,
and the bridge's endpoints with their token."""

import json
from datetime import date, datetime
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import nowdate

from shifa.connect import lab_interface
from shifa.connect import lab_protocols as p
from shifa.laboratory.orders import setup_lab_orders
from shifa.setup.outpatient import APPOINTMENT_TYPES, setup_outpatient
from shifa.tests.test_accounts import company, make_patient, make_practitioner

TOKEN = "lab-token-for-tests"


def astm(sample_id, framed=False):
	"""The Odoo suite's Sysmex XN-550 message: WBC and HGB mapped, MCV not."""
	records = [
		"H|\\^&|||XN-550",
		"P|1",
		"O|1|%s^1||^^^WBC\\^^^HGB|R" % sample_id,
		"R|1|^^^WBC^1|7.85|10^3/uL|4-11|N||F",
		"R|2|^^^HGB^1|135|g/L|120-170|N||F",
		"R|3|^^^MCV^1|88|fL||N||F",
		"L|1|N",
	]
	text = "\r".join(records) + "\r"
	return "\x05" + "".join(p.frame_astm(text)) + "\x04" if framed else text


def oru(sample_id, control="MSG001"):
	return "\r".join(
		[
			"MSH|^~\\&|BS240|LAB|LIS|HOSP|20261215||ORU^R01|%s|P|2.3.1" % control,
			"PID|1||SOMEONE-ELSE",
			"OBR|1||%s|^CBC" % sample_id,
			"OBX|1|NM|WBC^White cells||12.4|10^3/uL|4-11|H|||F",
		]
	)


class TestLabProtocols(IntegrationTestCase):
	def test_astm_records_plain_and_framed(self):
		for framed in (False, True):
			samples, queries = p.parse_astm(astm("2612000123", framed))
			self.assertEqual(queries, [])
			self.assertEqual(samples[0]["sample_id"], "2612000123")
			self.assertEqual(
				[(r["code"], r["value"], r["unit"], r["flag"]) for r in samples[0]["results"]],
				[("WBC", "7.85", "10^3/uL", "N"), ("HGB", "135", "g/L", "N"), ("MCV", "88", "fL", "N")],
			)

	def test_frames_and_checksum(self):
		frames = p.frame_astm("H|\\^&\r")
		# 1 H | \\ ^ & CR ETX = 485, modulo 256 = 0xE5
		self.assertEqual(frames, ["\x021H|\\^&\r\x03E5\r\n"])
		self.assertEqual(p.check_frames("".join(frames)), [])
		self.assertTrue(p.check_frames(frames[0].replace("E5", "E6")))
		# a long message is split in 240-character frames numbered 1, 2, … ending with ETB, then ETX
		long = p.frame_astm("R|" + "x" * 500)
		self.assertEqual(len(long), 3)
		self.assertTrue(long[0].startswith("\x021") and "\x17" in long[0])
		self.assertTrue(long[2].startswith("\x023") and "\x03" in long[2])
		self.assertEqual(p.strip_astm_frames("".join(long)), "R|" + "x" * 500)

	def test_host_query_and_order(self):
		samples, queries = p.parse_astm("H|\\^&\rQ|1|^2612000123||^^^ALL\rL|1|N\r")
		self.assertEqual((samples, queries), ([], ["2612000123"]))
		order = p.build_astm_order(
			"2612000123", ["HGB", "WBC"], "F-1", "Ali|Hasan", date(1990, 5, 1), "Male", now=datetime(2026, 12, 15, 9, 0)
		)
		self.assertIn("^^^HGB\\^^^WBC", order)
		self.assertIn("P|1||F-1||Ali Hasan||19900501|M", order)
		samples, __ = p.parse_astm("".join(p.frame_astm(order)))
		self.assertEqual(samples[0]["sample_id"], "2612000123")

	def test_hl7_oru_and_ack(self):
		samples, __ = p.parse_hl7_oru("\x0b" + oru("S-1") + "\x1c\r")
		self.assertEqual(samples, [{"sample_id": "S-1", "results": [{"code": "WBC", "value": "12.4", "unit": "10", "flag": "H"}]}])
		ack = p.hl7_ack(oru("S-1"))
		self.assertIn("MSA|AA|MSG001", ack)
		self.assertIn("|ACK|MSG001|", ack)
		# the sample id from SPM when OBR has none
		spm = "MSH|^~\\&|X\rOBR|1\rSPM|1|S-2\rOBX|1|NM|GLU||5.4|mmol/L||N"
		self.assertEqual(p.parse_hl7_oru(spm)[0][0]["sample_id"], "S-2")

	def test_json_and_conversion(self):
		samples, __ = p.parse(p.JSON, {"sample_id": "S-3", "results": [{"code": "GLU", "value": "99"}]})
		self.assertEqual(samples[0]["results"][0]["code"], "GLU")
		self.assertEqual(p.convert("135", 0.1, 1), "13.5")
		self.assertEqual(p.convert("7,85"), "7.85")
		self.assertEqual(p.convert(">500", 0.1, 1), ">500")
		self.assertEqual(p.convert("Positive"), "Positive")


class TestLabInterface(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_outpatient()
		setup_lab_orders()
		frappe.db.set_single_value("Shifa Settings", "outpatient_pay_first", 0)
		cls.template = frappe.get_doc(
			{
				"doctype": "Lab Test Template",
				"lab_test_name": f"CBC T {frappe.generate_hash(length=4)}",
				"lab_test_code": f"CBCT{frappe.generate_hash(length=4)}",
				"lab_test_template_type": "Compound",
				"department": frappe.db.get_value("Medical Department", {}, "name"),
				"lab_test_group": frappe.db.get_value("Item Group", {"is_group": 0}, "name"),
				"lab_test_rate": 10000,
				"is_billable": 1,
				"normal_test_templates": [
					{"lab_test_event": "WBC", "normal_range": "4-11"},
					{"lab_test_event": "HGB", "normal_range": "12-17"},
				],
			}
		).insert(ignore_permissions=True)
		code = f"TA{frappe.generate_hash(length=4)}"
		cls.analyzer = frappe.get_doc(
			{
				"doctype": "Lab Analyzer",
				"analyzer_name": "Test Analyzer",
				"analyzer_code": code,
				"protocol": "ASTM",
				"host_query": 1,
				"mappings": [
					{"analyzer_code": "WBC", "lab_test_template": cls.template.name, "result_name": "WBC"},
					{"analyzer_code": "HGB", "lab_test_template": cls.template.name, "result_name": "HGB", "conversion_factor": 0.1, "decimals": 1},
				],
			}
		).insert(ignore_permissions=True)
		cls.hl7_analyzer = frappe.get_doc(
			{
				"doctype": "Lab Analyzer",
				"analyzer_name": "HL7 Analyzer",
				"analyzer_code": code + "H",
				"protocol": "HL7",
				"mappings": [{"analyzer_code": "WBC", "lab_test_template": cls.template.name, "result_name": "WBC"}],
			}
		).insert(ignore_permissions=True)
		settings = frappe.get_single("Shifa Settings")
		settings.lab_interface_token = TOKEN
		settings.flags.ignore_mandatory = True
		settings.save(ignore_permissions=True)

	def ordered_test(self):
		encounter = frappe.get_doc(
			{
				"doctype": "Patient Encounter",
				"patient": make_patient().name,
				"practitioner": make_practitioner().name,
				"appointment_type": APPOINTMENT_TYPES[0][0],
				"encounter_date": nowdate(),
				"company": company(),
				"lab_test_prescription": [{"lab_test_code": self.template.name}],
			}
		)
		encounter.insert(ignore_permissions=True)
		encounter.submit()
		order = encounter.lab_test_prescription[0].service_request
		return frappe.get_doc("Lab Test", {"service_request": order})

	def results(self, lab_test):
		lab_test.reload()
		return {row.lab_test_name: (row.result_value, row.lab_test_comment) for row in lab_test.normal_test_items}

	def test_mapping_validation(self):
		doc = frappe.get_doc(
			{
				"doctype": "Lab Analyzer",
				"analyzer_name": "Bad",
				"analyzer_code": "BAD CODE",
				"mappings": [{"analyzer_code": "WBC", "lab_test_template": self.template.name}],
			}
		)
		self.assertRaises(frappe.ValidationError, doc.insert)
		doc.analyzer_code = f"OK{frappe.generate_hash(length=4)}"
		doc.append("mappings", {"analyzer_code": "wbc", "lab_test_template": self.template.name})
		self.assertRaises(frappe.ValidationError, doc.insert)

	def test_astm_results_fill_the_lab_test(self):
		lab_test = self.ordered_test()
		self.assertTrue(lab_test.sample)
		for framed in (False, True):
			message = lab_interface.receive(self.analyzer, astm(lab_test.sample, framed))
			self.assertEqual(message.message_status, "Partly Matched", "MCV is not mapped")
			self.assertEqual(message.result_count, 2)
			self.assertIn("MCV", message.log)
			self.assertEqual(message.lab_tests, lab_test.name)
		values = self.results(lab_test)
		self.assertEqual(values["WBC"][0], "7.85")
		self.assertEqual(values["HGB"][0], "13.5", "g/L to g/dL, one decimal")
		self.assertIn("Test Analyzer", values["WBC"][1])
		self.assertEqual(lab_test.docstatus, 0, "the technician still checks and submits")

	def test_unmatched_and_process_again(self):
		lab_test = self.ordered_test()
		message = lab_interface.receive(self.analyzer, astm("HLC-SC-1999-99999"))
		self.assertEqual(message.message_status, "Sample Not Found")
		self.assertEqual(self.results(lab_test)["WBC"][0] or "", "")
		message.raw_message = message.raw_message.replace("HLC-SC-1999-99999", lab_test.sample.lower())
		message.save()
		self.assertEqual(lab_interface.reprocess(message.name), "Partly Matched")
		self.assertEqual(self.results(lab_test)["WBC"][0], "7.85")

	def test_hl7_ignores_the_patient_id_sent(self):
		lab_test = self.ordered_test()
		message = lab_interface.receive(self.hl7_analyzer, "\x0b" + oru(lab_test.sample) + "\x1c\r")
		self.assertEqual(message.message_status, "Processed")
		self.assertEqual(self.results(lab_test)["WBC"][0], "12.4")
		self.assertIn("(H)", self.results(lab_test)["WBC"][1])
		# a barcode that is not a sample of the hospital matches nothing
		message = lab_interface.receive(self.hl7_analyzer, oru("NOT-A-SAMPLE"))
		self.assertEqual(message.message_status, "Sample Not Found")

	def test_error_kept(self):
		json_analyzer = frappe.get_doc(
			{"doctype": "Lab Analyzer", "analyzer_name": "J", "analyzer_code": f"J{frappe.generate_hash(length=4)}", "protocol": "JSON"}
		).insert(ignore_permissions=True)
		message = lab_interface.receive(json_analyzer, "not json")
		self.assertEqual(message.message_status, "Error")

	def call(self, fn, token=TOKEN, body="", **kwargs):
		headers = {"Authorization": f"Bearer {token}"} if token else {}
		with patch("frappe.get_request_header", side_effect=lambda key, default=None: headers.get(key, default)), patch(
			"shifa.connect.lab_interface.raw_body", return_value=body
		), patch("shifa.connect.lab_interface.json_body", return_value=None):
			response = fn(**kwargs)
		frappe.set_user("Administrator")
		return response.status_code, json.loads(response.get_data(as_text=True))

	def test_endpoints(self):
		lab_test = self.ordered_test()
		code = self.analyzer.name
		self.assertEqual(self.call(lab_interface.receive_message, "wrong", astm(lab_test.sample), analyzer=code)[0], 401)
		self.assertEqual(self.call(lab_interface.receive_message, None, astm(lab_test.sample), analyzer=code)[0], 401)
		self.assertEqual(self.call(lab_interface.receive_message, TOKEN, "", analyzer="NOPE")[0], 404)
		status, body = self.call(lab_interface.receive_message, TOKEN, astm(lab_test.sample), analyzer=code)
		self.assertEqual((status, body["results"], body["state"]), (200, 2, "Partly Matched"))

		query = "H|\\^&\rQ|1|^%s||^^^ALL\rL|1|N\r" % lab_test.sample
		status, body = self.call(lab_interface.receive_message, TOKEN, query, analyzer=code)
		self.assertEqual(len(body["orders"]), 1)
		self.assertIn("^^^HGB\\^^^WBC", body["orders"][0])
		self.assertIn(lab_test.sample, body["orders"][0])

		status, body = self.call(lab_interface.orders, TOKEN, analyzer=code, sample_id=lab_test.sample)
		self.assertEqual((status, body["tests"]), (200, ["HGB", "WBC"]))
		self.assertEqual(self.call(lab_interface.orders, "bad", analyzer=code, sample_id=lab_test.sample)[0], 401)
		self.assertEqual(self.call(lab_interface.orders, TOKEN, analyzer=code, sample_id="X")[0], 404)

		status, body = self.call(lab_interface.receive_message, TOKEN, oru(lab_test.sample, "C-7"), analyzer=self.hl7_analyzer.name)
		self.assertIn("MSA|AA|C-7", body["ack"])


class TestLabBridge(IntegrationTestCase):
	"""The bridge program on its own: the analyzer's side of the conversation is played from bytes."""

	def session(self, incoming, answer=None):
		from shifa.tools import lab_bridge

		data = bytearray(incoming)
		written = []

		def read(n):
			chunk = bytes(data[:n])
			del data[:n]
			return chunk

		sent = []

		class Client:
			def send(self, text):
				sent.append(text)
				return answer or {}

		return lab_bridge, read, written.append, Client(), sent, written

	def test_astm_session_acks_frames_and_forwards_the_message(self):
		text = astm("S-9")
		frames = "".join(p.frame_astm(text)).encode("latin-1")
		bridge, read, write, client, sent, written = self.session(b"\x05" + frames + b"\x04")
		bridge.AstmSession(read, write, client).run()
		self.assertEqual(sent, [text])
		self.assertEqual(written, [b"\x06", b"\x06"])

	def test_astm_session_naks_a_bad_checksum(self):
		frame = p.frame_astm("H|\\^&\r")[0].replace("E5", "00").encode("latin-1")
		bridge, read, write, client, sent, written = self.session(b"\x05" + frame + b"\x04")
		bridge.AstmSession(read, write, client).run()
		self.assertEqual(sent, [])
		self.assertEqual(written, [b"\x06", b"\x15"])

	def test_hl7_session_answers_with_the_ack(self):
		message = oru("S-1")
		bridge, read, write, client, sent, written = self.session(
			b"\x0b" + message.encode() + b"\x1c\r", answer={"ack": "MSH|ack\rMSA|AA|MSG001\r"}
		)
		bridge.HL7Session(read, write, client).run()
		self.assertEqual(sent, [message])
		self.assertEqual(written, [b"\x0bMSH|ack\rMSA|AA|MSG001\r\x1c\r"])
		self.assertIn("MSA|AA|MSG001", bridge.HL7Session.local_ack(message))

	def test_client_address(self):
		from shifa.tools.lab_bridge import ShifaClient

		client = ShifaClient("https://hospital.example.iq/", "SYSMEX 1", "t")
		self.assertEqual(
			client.url, "https://hospital.example.iq/api/method/shifa.connect.lab_interface.receive_message?analyzer=SYSMEX+1"
		)
