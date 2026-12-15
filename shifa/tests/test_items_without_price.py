import frappe
from frappe.tests import IntegrationTestCase

from shifa.overrides.sales_invoice import zero_priced
from shifa.shifa.report.items_without_price.items_without_price import execute


def service_item(rate=None):
	code = f"SRV-{frappe.generate_hash(length=6)}"
	frappe.get_doc(
		{"doctype": "Item", "item_code": code, "item_name": code, "item_group": "Services", "is_stock_item": 0, "stock_uom": "Nos"}
	).insert(ignore_permissions=True)
	if rate:
		price_list = frappe.db.get_single_value("Selling Settings", "selling_price_list") or "Standard Selling"
		frappe.get_doc({"doctype": "Item Price", "item_code": code, "price_list": price_list, "price_list_rate": rate}).insert(
			ignore_permissions=True
		)
	return code


class TestItemsWithoutPrice(IntegrationTestCase):
	def test_report_lists_services_without_price(self):
		missing, priced = service_item(), service_item(5000)
		codes = [row["item_code"] for row in execute({})[1]]
		self.assertIn(missing, codes)
		self.assertNotIn(priced, codes)

	def test_zero_lines_found_on_the_bill(self):
		invoice = frappe.new_doc("Sales Invoice")
		invoice.append("items", {"item_code": "A", "rate": 0, "price_list_rate": 0})
		invoice.append("items", {"item_code": "B", "rate": 0, "price_list_rate": 900, "discount_percentage": 100})
		invoice.append("items", {"item_code": "C", "rate": 1000, "price_list_rate": 1000})
		self.assertEqual([item.item_code for item in zero_priced(invoice)], ["A"])
