import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt, nowdate

from shifa.accounts.doctor_bills import SHARE_ITEM, make_doctor_purchase_invoices, setup_doctor_bills
from shifa.setup.outpatient import setup_outpatient
from shifa.tests.test_accounts import company, make_invoice, make_patient, make_practitioner


def make_supplier():
	return frappe.get_doc(
		{
			"doctype": "Supplier",
			"supplier_name": f"د. زائر {frappe.generate_hash(length=4)}",
			"supplier_group": frappe.db.get_value("Supplier Group", {"is_group": 0}, "name"),
		}
	).insert(ignore_permissions=True)


def share_rule(practitioner, percent):
	frappe.get_doc(
		{
			"doctype": "Doctor Share Rule",
			"practitioner": practitioner.name,
			"applies_to": "All Services",
			"share_type": "Percentage",
			"share_value": percent,
		}
	).insert(ignore_permissions=True)


class TestDoctorPurchaseInvoices(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_outpatient()
		setup_doctor_bills()

	def test_visiting_doctor_billed_once(self):
		visiting = make_practitioner()
		supplier = make_supplier()
		visiting.db_set("supplier", supplier.name)
		no_supplier = make_practitioner()
		for doctor in (visiting, no_supplier):
			share_rule(doctor, 40)
		patient = make_patient()
		make_invoice(patient, visiting, 50000)
		make_invoice(patient, no_supplier, 10000)

		result = make_doctor_purchase_invoices(company(), nowdate(), nowdate())
		bills = frappe.get_all(
			"Purchase Invoice", filters={"shifa_practitioner": visiting.name, "docstatus": 0}, fields=["name", "supplier"]
		)
		self.assertEqual([b.supplier for b in bills], [supplier.name])
		self.assertIn(bills[0].name, result.created)
		bill = frappe.get_doc("Purchase Invoice", bills[0].name)
		self.assertEqual(bill.items[0].item_code, SHARE_ITEM)
		self.assertEqual(flt(bill.grand_total), 20000)  # 40% of 50,000
		self.assertIn(no_supplier.practitioner_name, [s["name"] for s in result.skipped])

		again = make_doctor_purchase_invoices(company(), nowdate(), nowdate())
		self.assertNotIn(visiting.name, again.created)
		self.assertIn(visiting.practitioner_name, [s["name"] for s in again.skipped])
