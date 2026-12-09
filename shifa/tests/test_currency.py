import frappe
from frappe.tests import IntegrationTestCase

from shifa.setup.currency import relabel_currency
from shifa.setup.install import BASE_CURRENCY


class TestRelabelCurrency(IntegrationTestCase):
	def test_lek_becomes_dinar(self):
		name = "_Test Lek List"
		if not frappe.db.exists("Price List", name):
			frappe.get_doc(
				{"doctype": "Price List", "price_list_name": name, "currency": "ALL", "selling": 1}
			).insert(ignore_permissions=True)
		frappe.db.set_value("Price List", name, "currency", "ALL")
		changed = relabel_currency("ALL")
		self.assertEqual(frappe.db.get_value("Price List", name, "currency"), BASE_CURRENCY)
		self.assertIn("Price List.currency", changed)

	def test_same_currency_does_nothing(self):
		self.assertEqual(relabel_currency(BASE_CURRENCY), {})
