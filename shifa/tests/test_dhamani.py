"""Dhamani (the Health Insurance Authority) with every Authority call mocked, after the Odoo suite's
tests: the eligibility check by hand and by API, the claim fields carried on the insurer's
invoice, the checks before a claim is sent, the JSON and Excel claim file, submission and the
Authority's answer."""

import io
import json
import random
from unittest.mock import MagicMock, patch

import frappe
from frappe import _
from frappe.tests import IntegrationTestCase
from frappe.utils import nowdate

from shifa.accounts.contracts import split_for_contract
from shifa.connect import dhamani
from shifa.setup.integrations import setup_integrations
from shifa.setup.outpatient import APPOINTMENT_TYPES, CONSULTATION_ITEM, setup_outpatient
from shifa.tests.test_accounts import company
from shifa.tests.test_contracts import draft_invoice, make_contract

POST = "shifa.connect.dhamani.requests.post"
REQUEST = "shifa.connect.dhamani.requests.request"
DIAGNOSIS = "ارتفاع ضغط الدم الأساسي (I10)"


def fake(data, status=200):
	response = MagicMock(status_code=status, text=json.dumps(data))
	response.json.return_value = data
	return response


def configure(**values):
	settings = frappe.get_single("Shifa Settings")
	settings.update(
		{
			"dhamani_mode": "Manual",
			"dhamani_provider_code": "HOSP-001",
			"dhamani_api_url": "",
			"dhamani_client_id": "",
			**values,
		}
	)
	settings.flags.ignore_mandatory = True
	settings.save(ignore_permissions=True)


def api_mode():
	configure(dhamani_mode="API", dhamani_api_url="https://dhamani.test", dhamani_client_id="cid", dhamani_client_secret="sec")


def file_bytes(file_url):
	return frappe.get_doc("File", {"file_url": file_url}).get_content()


class TestDhamani(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_outpatient()
		setup_integrations()
		frappe.db.set_value("Item", CONSULTATION_ITEM, "shifa_hia_service_code", "HIA-CONS-01")
		if not frappe.db.exists("Diagnosis", DIAGNOSIS):
			frappe.get_doc({"doctype": "Diagnosis", "diagnosis": DIAGNOSIS}).insert(ignore_permissions=True)
		cls.practitioner = frappe.get_doc(
			{"doctype": "Healthcare Practitioner", "first_name": f"د. {frappe.generate_hash(length=4)}", "shifa_license_number": "IMC-555"}
		).insert(ignore_permissions=True)

	def setUp(self):
		configure()
		self.contract = make_contract(discount=0, patient_share=10, is_dhamani=1)
		self.patient = self.beneficiary()

	def beneficiary(self, number="DH-123", national_id=True):
		if national_id is True:
			national_id = str(random.randint(10**11, 10**12 - 1))
		return frappe.get_doc(
			{
				"doctype": "Patient",
				"first_name": f"مستفيد {frappe.generate_hash(length=4)}",
				"sex": "Male",
				"shifa_payer_contract": self.contract.name,
				"shifa_dhamani_beneficiary": number,
				"shifa_national_id": national_id,
			}
		).insert(ignore_permissions=True)

	def visit(self, patient, diagnosis=True):
		"""The doctor's encounter with the diagnosis, then the split invoice; returns the insurer's invoice."""
		frappe.get_doc(
			{
				"doctype": "Patient Encounter",
				"patient": patient.name,
				"practitioner": self.practitioner.name,
				"appointment_type": APPOINTMENT_TYPES[0][0],
				"encounter_date": nowdate(),
				"company": company(),
				"diagnosis": [{"diagnosis": DIAGNOSIS}] if diagnosis else [],
			}
		).insert(ignore_permissions=True)
		invoice = draft_invoice(patient, 20000)
		result = split_for_contract(invoice.name)
		theirs = frappe.get_doc("Sales Invoice", result["contract_invoice"])
		theirs.submit()
		return theirs

	def claim(self):
		claim = frappe.get_doc(
			{
				"doctype": "Dhamani Claim",
				"payer_contract": self.contract.name,
				"company": company(),
				"from_date": nowdate(),
				"to_date": nowdate(),
			}
		).insert(ignore_permissions=True)
		claim.get_invoices()
		return claim

	def test_manual_eligibility_needs_the_portal_reference(self):
		check = frappe.get_doc({"doctype": "Dhamani Eligibility Check", "patient": self.patient.name, "result": "Eligible"})
		self.assertRaises(frappe.ValidationError, check.insert, ignore_permissions=True)
		check.reference = "PORTAL-77"
		check.insert(ignore_permissions=True)
		self.assertEqual(check.beneficiary_number, "DH-123")
		self.assertEqual(dhamani.eligibility_reference(self.patient.name, nowdate()), "PORTAL-77")

		invoice = self.visit(self.patient)
		self.assertEqual(invoice.shifa_eligibility_reference, "PORTAL-77")
		self.assertEqual(invoice.shifa_claim_diagnoses, "I10")
		self.assertEqual(invoice.shifa_doctor_license, "IMC-555")
		self.assertEqual(str(invoice.shifa_service_date), nowdate())

		# a later check that finds the patient not eligible stops the reference
		frappe.get_doc({"doctype": "Dhamani Eligibility Check", "patient": self.patient.name, "result": "Not Eligible"}).insert(
			ignore_permissions=True
		)
		self.assertIsNone(dhamani.eligibility_reference(self.patient.name, nowdate()))

	def test_api_eligibility(self):
		self.assertRaises(dhamani.DhamaniError, dhamani.call, "GET", "/x")
		api_mode()
		with patch(POST, return_value=fake({"access_token": "t"})) as post, patch(
			REQUEST, return_value=fake({"eligible": True, "reference": "E-1", "planCode": "GOV", "validUntil": "2099-12-31"})
		) as request:
			name = dhamani.new_eligibility_check(self.patient.name)
		self.assertEqual(post.call_args.kwargs["data"]["client_secret"], "sec")
		self.assertEqual(request.call_args.kwargs["json"]["beneficiaryNumber"], "DH-123")
		self.assertEqual(request.call_args.kwargs["json"]["providerCode"], "HOSP-001")
		self.assertEqual(request.call_args.kwargs["headers"]["Authorization"], "Bearer t")
		check = frappe.get_doc("Dhamani Eligibility Check", name)
		self.assertEqual((check.method, check.result, check.reference, check.plan_code), ("API", "Eligible", "E-1", "GOV"))
		self.assertIn('"planCode": "GOV"', check.response)

		with patch(POST, return_value=fake({"access_token": "t"})), patch(
			REQUEST, return_value=fake({"error": "down"}, status=503)
		):
			self.assertRaises(dhamani.DhamaniError, dhamani.check_with_api, name)

	def test_claim_file_submission_and_answer(self):
		frappe.get_doc(
			{"doctype": "Dhamani Eligibility Check", "patient": self.patient.name, "result": "Eligible", "reference": "PORTAL-9"}
		).insert(ignore_permissions=True)
		invoice = self.visit(self.patient)
		claim = self.claim()
		self.assertEqual([r.sales_invoice for r in claim.invoices], [invoice.name])
		self.assertFalse(claim.problems, claim.problems)
		self.assertEqual(claim.total_claimed, invoice.grand_total)
		# an invoice is claimed once: a second claim of the month does not take it again
		self.assertEqual(self.claim().invoices, [])

		claim.make_claim_file()
		claim.reload()
		self.assertEqual(claim.claim_status, "File Ready")
		data = json.loads(file_bytes(claim.json_file))
		self.assertEqual(data["format"], "HMS-HIA-CLAIM-1")
		self.assertEqual(data["providerCode"], "HOSP-001")
		self.assertEqual(data["encounterCount"], 1)
		encounter = data["encounters"][0]
		self.assertEqual(encounter["beneficiaryNumber"], "DH-123")
		self.assertEqual(encounter["nationalId"], self.patient.shifa_national_id)
		self.assertEqual(encounter["diagnoses"], ["I10"])
		self.assertEqual(encounter["doctorLicense"], "IMC-555")
		self.assertEqual(encounter["eligibilityReference"], "PORTAL-9")
		self.assertEqual(encounter["services"][0]["serviceCode"], "HIA-CONS-01")
		self.assertEqual(encounter["services"][0]["amount"], 18000)

		from openpyxl import load_workbook

		sheet = load_workbook(io.BytesIO(file_bytes(claim.excel_file))).active
		self.assertEqual(sheet.cell(1, 1).value, "Invoice")
		self.assertEqual(sheet.cell(2, 1).value, invoice.name)
		self.assertEqual(sheet.cell(2, 9).value, "I10")
		self.assertEqual(sheet.cell(2, 11).value, "HIA-CONS-01")
		self.assertEqual(sheet.cell(2, 15).value, 18000)

		api_mode()
		with patch(POST, return_value=fake({"access_token": "t"})), patch(REQUEST, return_value=fake({"reference": "CLM-9"})) as request:
			claim.send_to_dhamani()
		self.assertEqual(request.call_args.args[:2], ("POST", "https://dhamani.test/api/v1/claims"))
		claim.reload()
		self.assertEqual((claim.dhamani_reference, claim.claim_status), ("CLM-9", "Sent to Dhamani"))

		answer = {"encounters": [{"invoiceNumber": invoice.name, "status": "PARTIAL", "approvedAmount": 10000, "reason": "Tariff"}]}
		with patch(POST, return_value=fake({"access_token": "t"})), patch(REQUEST, return_value=fake(answer)) as request:
			claim.fetch_status()
		self.assertEqual(request.call_args.args[1], "https://dhamani.test/api/v1/claims/CLM-9")
		claim.reload()
		row = claim.invoices[0]
		self.assertEqual((row.claim_status, row.approved_amount, row.rejection_reason), ("Partly Approved", 10000, "Tariff"))
		self.assertEqual((claim.claim_status, claim.total_approved), ("Answered", 10000))

	def test_validation_before_sending(self):
		frappe.db.set_value("Item", CONSULTATION_ITEM, "shifa_hia_service_code", None)
		self.addCleanup(frappe.db.set_value, "Item", CONSULTATION_ITEM, "shifa_hia_service_code", "HIA-CONS-01")
		frappe.clear_cache(doctype="Item")
		patient = self.beneficiary(number=None, national_id=None)
		self.visit(patient, diagnosis=False)
		claim = self.claim()
		self.assertEqual(len(claim.problems.splitlines()), 3, claim.problems)
		api_mode()
		with patch(POST) as post, patch(REQUEST) as request:
			self.assertRaises(frappe.ValidationError, claim.send_to_dhamani)
		post.assert_not_called()
		request.assert_not_called()
		configure(dhamani_provider_code="")
		claim.save()
		self.assertIn(_("The HIA provider code is missing in Shifa Settings."), claim.problems)

	def test_missing_approval_is_listed(self):
		contract = make_contract(
			discount=0, patient_share=10, is_dhamani=1, approval_items=[{"applies_to": "Item", "item": CONSULTATION_ITEM}]
		)
		self.contract = contract
		patient = self.beneficiary()
		invoice = draft_invoice(patient, 20000)
		invoice.shifa_approval_number = "APP-1"
		invoice.save()
		theirs = frappe.get_doc("Sales Invoice", split_for_contract(invoice.name)["contract_invoice"])
		theirs.shifa_claim_diagnoses = "I10"
		theirs.submit()
		claim = self.claim()
		self.assertFalse(claim.problems, claim.problems)
		theirs.db_set("shifa_approval_number", "")
		claim.save()
		self.assertIn(_("{0}: no approval number for {1}").format(theirs.name + " / " + theirs.patient_name, theirs.items[0].item_name), claim.problems)

	def test_icd_codes(self):
		self.assertEqual(dhamani.icd_code(DIAGNOSIS), "I10")
		self.assertEqual(dhamani.icd_code("ذات الرئة (J18.9)"), "J18.9")
		self.assertEqual(dhamani.split_codes("i10, J18.9 ;E11.9"), ["I10", "J18.9", "E11.9"])
		self.assertIsNone(dhamani.icd_code("صداع"))

	def test_claim_only_for_dhamani_contracts(self):
		other = make_contract()
		claim = frappe.get_doc(
			{"doctype": "Dhamani Claim", "payer_contract": other.name, "company": company(), "from_date": nowdate(), "to_date": nowdate()}
		)
		self.assertRaises(frappe.ValidationError, claim.insert, ignore_permissions=True)
