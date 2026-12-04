import base64

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_to_date, now_datetime, nowdate

from shifa.barcode import (
	SAMPLE_LABEL_FORMAT,
	WRISTBAND_FORMAT,
	age_text,
	barcode_svg,
	normalize,
	patient_card,
	scan,
	wristband,
)
from shifa.inpatient.ward import create_ward
from shifa.setup.inpatient import UNIT_TYPES, setup_inpatient


def make_patient(**kwargs):
	return frappe.get_doc(
		{
			"doctype": "Patient",
			"first_name": f"مريض {frappe.generate_hash(length=4)}",
			"sex": "Female",
			"dob": add_days(nowdate(), -365 * 40 - 20),
			**kwargs,
		}
	).insert(ignore_permissions=True)


def lab_template():
	name = "Shifa Barcode Test CBC"
	if not frappe.db.exists("Lab Test Template", name):
		frappe.get_doc(
			{
				"doctype": "Lab Test Template",
				"lab_test_name": name,
				"lab_test_code": name,
				"lab_test_group": frappe.db.get_value("Item Group", {"is_group": 0}, "name"),
				"department": frappe.db.get_value("Medical Department", {}, "name"),
				"lab_test_template_type": "Single",
				"is_billable": 0,
			}
		).insert(ignore_permissions=True)
	return name


def sample_type():
	if not frappe.db.exists("Lab Test Sample", "دم"):
		frappe.get_doc({"doctype": "Lab Test Sample", "sample": "دم"}).insert(ignore_permissions=True)
	return "دم"


class TestBarcode(IntegrationTestCase):
	def test_barcode_matches_code128(self):
		from barcode import Code128

		uri = barcode_svg("HLC-PAT-2026-00001")
		self.assertTrue(uri.startswith("data:image/svg+xml;base64,"))
		svg = base64.b64decode(uri.split(",", 1)[1]).decode()
		modules = Code128("HLC-PAT-2026-00001").build()[0]
		widths = [int(w) for w in __import__("re").findall(r'<rect x="\d+" y="0" width="(\d+)"', svg)]
		self.assertEqual(sum(widths), modules.count("1"))
		self.assertEqual(len(widths), len([b for b in modules.replace("0", " ").split() if b]))

	def test_normalize_arabic_digits(self):
		self.assertEqual(normalize("  HLC-PAT-٢٠٢٦-٠٠٠١٢ "), "HLC-PAT-2026-00012")

	def test_age_text(self):
		today = nowdate()
		self.assertEqual(age_text(add_days(today, -10)), frappe._("{0} days").format(10))
		self.assertEqual(age_text(add_days(today, -200)), frappe._("{0} months").format(6))
		self.assertEqual(age_text(add_days(today, -365 * 35 - 30)), frappe._("{0} years").format(35))
		self.assertEqual(age_text(None), "")

	def test_wristband_renders(self):
		patient = make_patient(blood_group="O Positive", allergies="بنسلين")
		html = frappe.get_print("Patient", patient.name, WRISTBAND_FORMAT, no_letterhead=1)
		self.assertIn(patient.patient_name, html)
		self.assertIn("data:image/svg+xml;base64,", html)
		self.assertTrue(patient.shifa_file_number.isdigit())
		self.assertIn(patient.shifa_file_number, html)
		self.assertIn("بنسلين", html)
		self.assertIn(frappe._("{0} years").format(40), html)

	def test_wristband_shows_ward_and_bed(self):
		setup_inpatient()
		company = frappe.db.get_value("Company", {}, "name")
		ward = create_ward(f"ردهة {frappe.generate_hash(length=4)}", UNIT_TYPES[0][0], 2, company)
		patient = make_patient()
		record = frappe.get_doc(
			{"doctype": "Inpatient Record", "patient": patient.name, "company": company, "scheduled_date": nowdate(), "expected_length_of_stay": 3}
		).insert(ignore_permissions=True)
		record.admit(ward["beds"][1], add_to_date(now_datetime(), hours=-1))
		band = wristband(patient.name)
		self.assertEqual(band.admission.name, record.name)
		self.assertEqual(band.admission.ward, frappe.db.get_value("Healthcare Service Unit", ward["ward"], "healthcare_service_unit_name"))
		self.assertTrue(frappe.db.get_value("Healthcare Service Unit", ward["beds"][1], "healthcare_service_unit_name").endswith(band.admission.bed))
		self.assertNotIn(band.admission.ward, band.admission.bed)
		card = scan(record.name)
		self.assertEqual(card["patient"], patient.name)
		self.assertEqual(card["card"]["patient"]["admission"]["name"], record.name)

	def test_file_numbers_are_unique_digits(self):
		first, second = make_patient(), make_patient()
		self.assertTrue(first.shifa_file_number.isdigit())
		self.assertEqual(int(second.shifa_file_number), int(first.shifa_file_number) + 1)

	def test_patch_numbers_old_patients(self):
		from shifa.patches.v0_12.add_patient_file_numbers import execute

		patient = make_patient()
		frappe.db.set_value("Patient", patient.name, "shifa_file_number", None)
		execute()
		self.assertTrue(frappe.db.get_value("Patient", patient.name, "shifa_file_number"))

	def test_scan_patient_opens_card(self):
		patient = make_patient()
		res = scan(patient.shifa_file_number)
		self.assertEqual(res["patient"], patient.name)
		# Typed by hand without the leading zeros, or in Arabic digits.
		self.assertEqual(scan(str(int(patient.shifa_file_number)))["patient"], patient.name)
		self.assertEqual(scan(patient.shifa_file_number.translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")))["patient"], patient.name)
		self.assertNotIn("open", res)
		self.assertIn("lab", res["card"]["sections"])
		self.assertNotIn("barcode", res["card"]["patient"])

	def test_scan_sample_opens_lab_test(self):
		patient = make_patient()
		sample = frappe.get_doc(
			{"doctype": "Sample Collection", "patient": patient.name, "sample": sample_type(), "company": frappe.db.get_value("Company", {}, "name")}
		).insert(ignore_permissions=True)
		res = scan(sample.name)
		self.assertEqual(res["open"], {"doctype": "Sample Collection", "name": sample.name})

		test = frappe.get_doc(
			{"doctype": "Lab Test", "patient": patient.name, "patient_sex": "Female", "template": lab_template(), "sample": sample.name}
		).insert(ignore_permissions=True)
		res = scan(sample.name)
		self.assertEqual(res["open"], {"doctype": "Lab Test", "name": test.name})

		card = patient_card(patient.name)
		self.assertEqual({i["name"] for i in card["sections"]["lab"]}, {sample.name, test.name})

		html = frappe.get_print("Sample Collection", sample.name, SAMPLE_LABEL_FORMAT, no_letterhead=1)
		self.assertIn(sample.name, html)
		self.assertIn("Shifa Barcode Test CBC", html)
		self.assertIn(patient.patient_name, html)

	def test_scan_national_id(self):
		if not frappe.get_meta("Patient").has_field("shifa_national_id"):
			return
		national_id = "1999" + frappe.generate_hash(length=8)
		national_id = "".join(str(ord(c) % 10) for c in national_id)[:12]
		patient = make_patient(shifa_national_id=national_id)
		self.assertEqual(scan(national_id)["patient"], patient.name)

	def test_unknown_code(self):
		self.assertRaises(frappe.ValidationError, scan, "NO-SUCH-CODE-123")
