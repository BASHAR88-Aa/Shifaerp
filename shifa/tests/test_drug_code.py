import frappe
from frappe.tests import IntegrationTestCase

from shifa.overrides.medication import drug_code_for


class TestDrugCode(IntegrationTestCase):
	def test_medication_without_item_gets_one(self):
		for name, value in (("Tablet", "dosage_form"), ("mg", "uom_name")):
			doctype = "Dosage Form" if value == "dosage_form" else "UOM"
			if not frappe.db.exists(doctype, name):
				frappe.get_doc({"doctype": doctype, value: name}).insert()
		if not frappe.db.exists("Medication Class", "Shifa Test Class"):
			frappe.get_doc({"doctype": "Medication Class", "medication_class": "Shifa Test Class"}).insert()
		medication = frappe.get_doc(
			{
				"doctype": "Medication",
				"generic_name": "Shifa Test Drug",
				"strength": 500,
				"strength_uom": "mg",
				"dosage_form": "Tablet",
				"medication_class": "Shifa Test Class",
				"is_orderable": 1,
			}
		).insert()
		self.assertFalse(medication.linked_items)

		code = drug_code_for(medication.name)
		self.assertTrue(code)
		self.assertEqual(frappe.db.get_value("Item", code, "disabled"), 0)
		# asked again, the same Item comes back instead of a second one
		self.assertEqual(drug_code_for(medication.name), code)
		self.assertEqual(len(frappe.get_doc("Medication", medication.name).linked_items), 1)
