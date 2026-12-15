import frappe
from frappe.tests import IntegrationTestCase

from shifa.setup import starter_data as data
from shifa.setup.starter_pack import LAB_CODE_PREFIX, lab_test_name, load, medication_item_code


class TestStarterPack(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.first = load()

	def test_everything_loads(self):
		for key, result in self.first.items():
			self.assertEqual(result["failed"], [], key)
		lab_names = [lab_test_name(row[1], row[2]) for row in data.SINGLE_TESTS + data.PANELS + data.REPORTS]
		self.assertEqual(frappe.db.count("Lab Test Template", {"name": ("in", lab_names)}), len(lab_names))
		for exam, _abbr in data.IMAGING:
			self.assertTrue(frappe.db.exists("Observation Template", exam))
		self.assertEqual(
			frappe.db.count("Medication Linked Item", {"item_code": ("in", [medication_item_code(*row[:4]) for row in data.MEDICATIONS])}),
			len(data.MEDICATIONS),
		)

	def test_cbc_is_a_billable_panel(self):
		cbc = frappe.get_doc("Lab Test Template", lab_test_name("Complete Blood Count (CBC)", "صورة الدم الكاملة"))
		self.assertEqual(cbc.lab_test_template_type, "Compound")
		self.assertEqual(cbc.item, LAB_CODE_PREFIX + "CBC")
		self.assertEqual(cbc.sample, "دم")
		self.assertGreater(cbc.lab_test_rate, 0)
		self.assertIn("WBC", [row.lab_test_event for row in cbc.normal_test_templates])

	def test_medicine_is_orderable_with_its_brand(self):
		name = frappe.db.get_value(
			"Medication", {"generic_name": "Amoxicillin + Clavulanic Acid", "strength": 625, "dosage_form": "Tablet"}
		)
		self.assertEqual(name, "Tablet Amoxicillin + Clavulanic Acid 625mg")
		medication = frappe.get_doc("Medication", name)
		self.assertTrue(medication.is_orderable)
		self.assertEqual(medication.default_prescription_dosage, "BID")
		row = medication.linked_items[0]
		self.assertEqual(row.brand, "Augmentin")
		self.assertEqual(frappe.db.get_value("Item", row.item, "item_group"), "Drug")

	def test_running_again_keeps_the_hospitals_edits(self):
		name = lab_test_name("Fasting Blood Sugar", "سكر الصائم")
		frappe.db.set_value("Lab Test Template", name, "lab_test_normal_range", "74 - 106")
		again = load()
		for key, result in again.items():
			self.assertEqual(result["added"], 0, key)
			self.assertEqual(result["failed"], [], key)
		self.assertEqual(frappe.db.get_value("Lab Test Template", name, "lab_test_normal_range"), "74 - 106")

	def test_operations_are_billable_with_anaesthesia_fee(self):
		from shifa.setup.starter_data import OPERATIONS

		code, english, arabic, department, _fee, anaesthesia_fee, _minutes = OPERATIONS[-1]
		operation = frappe.get_doc("Clinical Procedure Template", arabic)
		self.assertEqual(operation.description, english)
		self.assertEqual(operation.item, code)
		self.assertTrue(operation.is_billable)
		self.assertEqual(operation.shifa_anaesthesia_fee, anaesthesia_fee)
		self.assertEqual(operation.medical_department, department)
		self.assertGreaterEqual(frappe.db.count("Clinical Procedure Template", {"name": ("in", [o[2] for o in OPERATIONS])}), 50)
