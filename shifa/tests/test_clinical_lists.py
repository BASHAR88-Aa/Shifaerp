import frappe
from frappe.tests import IntegrationTestCase

from shifa.setup.clinical_lists import DEPARTMENTS, DIAGNOSES, DOSAGES, setup_clinical_lists


class TestClinicalLists(IntegrationTestCase):
	def test_lists_created_once(self):
		setup_clinical_lists()
		setup_clinical_lists()
		for department in DEPARTMENTS:
			self.assertTrue(frappe.db.exists("Medical Department", department))
		name, code = DIAGNOSES[-1]
		self.assertTrue(frappe.db.exists("Diagnosis", f"{name} ({code})"))
		self.assertGreaterEqual(len(DIAGNOSES), 150)
		stat = frappe.get_doc("Prescription Dosage", "STAT")
		self.assertEqual(len(stat.dosage_strength), 1)
		self.assertEqual(len(frappe.get_doc("Prescription Dosage", "q8h").dosage_strength), 3)
		self.assertEqual(set(DOSAGES), set(frappe.get_all("Prescription Dosage", filters={"name": ("in", list(DOSAGES))}, pluck="name")))
