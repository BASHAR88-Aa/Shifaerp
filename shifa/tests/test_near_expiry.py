import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, nowdate

from shifa.shifa.report.near_expiry_medicines.near_expiry_medicines import execute


def make_medicine(item_code):
	if not frappe.db.exists("Item", item_code):
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": item_code,
				"item_group": "Drug" if frappe.db.exists("Item Group", "Drug") else "Products",
				"stock_uom": "Nos",
				"is_stock_item": 1,
				"has_batch_no": 1,
				"has_expiry_date": 1,
			}
		).insert(ignore_permissions=True)


def receive_batch(item_code, batch_no, expiry_date, qty, warehouse):
	# ERPNext refuses to receive an already-expired batch, so receive it first and
	# move the expiry date afterwards, as if the stock had been sitting on the shelf.
	frappe.get_doc(
		{"doctype": "Batch", "batch_id": batch_no, "item": item_code, "expiry_date": add_days(nowdate(), 1000)}
	).insert(ignore_permissions=True)
	entry = frappe.get_doc(
		{
			"doctype": "Stock Entry",
			"stock_entry_type": "Material Receipt",
			"company": frappe.db.get_value("Warehouse", warehouse, "company"),
			"items": [
				{
					"item_code": item_code,
					"qty": qty,
					"t_warehouse": warehouse,
					"basic_rate": 1000,
					"use_serial_batch_fields": 1,
					"batch_no": batch_no,
				}
			],
		}
	)
	entry.insert(ignore_permissions=True)
	entry.submit()
	frappe.db.set_value("Batch", batch_no, "expiry_date", expiry_date)


class TestNearExpiryMedicines(IntegrationTestCase):
	def setUp(self):
		self.warehouse = frappe.db.get_value("Warehouse", {"is_group": 0, "warehouse_name": "Stores"}, "name")
		self.item = "_Test Amoxicillin 500"
		make_medicine(self.item)
		suffix = frappe.generate_hash(length=5)
		receive_batch(self.item, f"EXP-{suffix}", add_days(nowdate(), -5), 10, self.warehouse)
		receive_batch(self.item, f"SOON-{suffix}", add_days(nowdate(), 20), 30, self.warehouse)
		receive_batch(self.item, f"FAR-{suffix}", add_days(nowdate(), 400), 50, self.warehouse)
		self.suffix = suffix

	def batches(self, **filters):
		_columns, rows, _m, _c, summary = execute({"item_code": self.item, **filters})
		return [r for r in rows if r.batch_no.endswith(self.suffix)], summary

	def test_lists_expired_and_soon_not_far(self):
		rows, summary = self.batches(days=90)
		self.assertEqual([r.batch_no.split("-")[0] for r in rows], ["EXP", "SOON"])
		self.assertEqual(rows[0].qty, 10)
		self.assertLess(rows[0].days_left, 0)
		self.assertEqual(rows[1].warehouse, self.warehouse)
		self.assertGreaterEqual(summary[0]["value"], 1)

	def test_can_hide_expired(self):
		rows, _summary = self.batches(days=90, include_expired=0)
		self.assertEqual([r.batch_no.split("-")[0] for r in rows], ["SOON"])
