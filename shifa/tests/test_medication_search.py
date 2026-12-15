import frappe
from frappe.tests import IntegrationTestCase

from shifa.overrides.medication import get_medications_query


def make_item(item_code, **values):
	if not frappe.db.exists("Item", item_code):
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": item_code,
				"item_group": "Drug" if frappe.db.exists("Item Group", "Drug") else "Products",
				"stock_uom": "Nos",
				"is_stock_item": 1,
				**values,
			}
		).insert(ignore_permissions=True)
	return item_code


def make_medication(generic_name):
	if not frappe.db.exists("Dosage Form", "Tablet"):
		frappe.get_doc({"doctype": "Dosage Form", "dosage_form": "Tablet"}).insert(ignore_permissions=True)
	if not frappe.db.exists("Medication Class", "_Test Shifa Class"):
		frappe.get_doc({"doctype": "Medication Class", "medication_class": "_Test Shifa Class"}).insert(ignore_permissions=True)
	doc = frappe.get_doc(
		{
			"doctype": "Medication",
			"generic_name": generic_name,
			"dosage_form": "Tablet",
			"strength": 500,
			"strength_uom": "Nos",
			"medication_class": "_Test Shifa Class",
		}
	).insert(ignore_permissions=True)
	return doc.name


def link_row(medication, item=None, item_code=None):
	"""Add a Linked Items row straight to the table, the way older saves or imports left it"""
	frappe.get_doc(
		{
			"doctype": "Medication Linked Item",
			"parent": medication,
			"parenttype": "Medication",
			"parentfield": "linked_items",
			"item": item,
			"item_code": item_code,
			"is_billable": 1,
		}
	).db_insert()


def search(medication, txt=""):
	filters = {"is_stock_item": 1, "medication": medication}
	return [row[0] for row in get_medications_query("Item", txt, "name", 0, 20, filters)]


class TestMedicationSearch(IntegrationTestCase):
	def test_row_with_hidden_item_column_is_found(self):
		item = make_item("_Test Shifa Para Linked")
		medication = make_medication("_Test Shifa Para A")
		link_row(medication, item=item, item_code=item)
		self.assertEqual(search(medication), [item])

	def test_row_with_only_item_code_is_found(self):
		item = make_item("_Test Shifa Para Typed")
		medication = make_medication("_Test Shifa Para B")
		link_row(medication, item_code=item)
		self.assertEqual(search(medication), [item])

	def test_medication_without_items_offers_stock_items(self):
		item = make_item("_Test Shifa Para Unlinked")
		medication = make_medication("_Test Shifa Para C")
		results = get_medications_query(
			"Item", "_Test Shifa Para Unlinked", "name", 0, 20, {"is_stock_item": 1, "medication": medication}
		)
		self.assertEqual([row[0] for row in results], [item])
		self.assertIn("indicator-pill orange", results[0][-1])

	def test_disabled_item_is_not_offered(self):
		item = make_item("_Test Shifa Para Disabled", disabled=1)
		medication = make_medication("_Test Shifa Para D")
		link_row(medication, item=item, item_code=item)
		self.assertNotIn(item, search(medication))
