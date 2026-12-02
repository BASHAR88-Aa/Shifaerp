import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt, nowdate

from shifa.setup.stores import GROUP, STORES, setup_hospital_stores
from shifa.shifa.report.department_consumption.department_consumption import execute as consumption
from shifa.shifa.report.reorder_alerts.reorder_alerts import execute as reorder_alerts


def company():
	return frappe.db.get_value("Company", {}, "name")


def store(name):
	return f"{name} - {frappe.get_cached_value('Company', company(), 'abbr')}"


def make_item(reorder=None):
	code = f"_Test Gauze {frappe.generate_hash(length=5)}"
	item = frappe.get_doc(
		{"doctype": "Item", "item_code": code, "item_group": "Consumable" if frappe.db.exists("Item Group", "Consumable") else "Products", "stock_uom": "Nos", "is_stock_item": 1}
	)
	for warehouse, level in (reorder or {}).items():
		item.append("reorder_levels", {"warehouse": warehouse, "warehouse_reorder_level": level, "warehouse_reorder_qty": level * 3, "material_request_type": "Purchase"})
	item.insert(ignore_permissions=True)
	return code


def stock_entry(purpose, item_code, qty, source=None, target=None):
	entry = frappe.get_doc(
		{
			"doctype": "Stock Entry",
			"stock_entry_type": purpose,
			"company": company(),
			"items": [{"item_code": item_code, "qty": qty, "s_warehouse": source, "t_warehouse": target, "basic_rate": 500}],
		}
	)
	entry.insert(ignore_permissions=True)
	entry.submit()
	return entry


class TestHospitalStores(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_hospital_stores()

	def test_stores_created_under_group(self):
		self.assertEqual(frappe.db.get_value("Warehouse", store(GROUP), "is_group"), 1)
		for name in STORES:
			self.assertEqual(frappe.db.get_value("Warehouse", store(name), "parent_warehouse"), store(GROUP))
		setup_hospital_stores()  # idempotent

	def test_reorder_alerts(self):
		pharmacy = store(STORES[1])
		low = make_item({pharmacy: 10})
		fine = make_item({pharmacy: 10})
		empty = make_item({pharmacy: 5})
		stock_entry("Material Receipt", low, 3, target=pharmacy)
		stock_entry("Material Receipt", fine, 20, target=pharmacy)

		_cols, rows, _m, _c, summary = reorder_alerts({"warehouse": pharmacy})
		codes = [r.item_code for r in rows]
		self.assertIn(low, codes)
		self.assertIn(empty, codes)
		self.assertNotIn(fine, codes)
		self.assertLess(codes.index(empty), codes.index(low))  # out of stock first

	def test_consumption_excludes_internal_transfers(self):
		main, pharmacy = store(STORES[0]), store(STORES[1])
		code = make_item()
		stock_entry("Material Receipt", code, 10, target=main)
		stock_entry("Material Transfer", code, 6, source=main, target=pharmacy)
		stock_entry("Material Issue", code, 4, source=pharmacy)

		_cols, rows, _m, _c, _s = consumption({"from_date": nowdate(), "to_date": nowdate(), "by_item": 1})
		mine = [r for r in rows if r.item_code == code]
		self.assertEqual([(r.warehouse, flt(r.qty)) for r in mine], [(pharmacy, 4)])
		self.assertEqual(flt(mine[0].value), 2000)
