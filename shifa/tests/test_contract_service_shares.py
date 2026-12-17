import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt, nowdate

from shifa.accounts.contracts import split_for_contract
from shifa.accounts.payments import ensure_customer
from shifa.setup.inpatient import UNIT_TYPES, setup_inpatient
from shifa.setup.outpatient import CONSULTATION_ITEM, setup_outpatient
from shifa.tests.test_contracts import make_contract, make_patient

BED_ITEM = UNIT_TYPES[0][1]


def medicine_item():
	code = f"باراسيتامول {frappe.generate_hash(length=4)}"
	frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": code,
			"item_group": frappe.db.get_value("Item Group", {"is_group": 0}, "name"),
			"stock_uom": "Nos",
			"is_stock_item": 1,
		}
	).insert(ignore_permissions=True)
	return code


def invoice_with(patient, lines, approval=None):
	return frappe.get_doc(
		{
			"doctype": "Sales Invoice",
			"company": frappe.db.get_value("Company", {}, "name"),
			"customer": ensure_customer(patient.name),
			"patient": patient.name,
			"posting_date": nowdate(),
			"due_date": nowdate(),
			"shifa_approval_number": approval,
			"items": [{"item_code": code, "qty": qty, "rate": rate} for code, qty, rate in lines],
		}
	).insert(ignore_permissions=True)


class TestContractServiceShares(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_outpatient()
		setup_inpatient()
		cls.medicine = medicine_item()

	def odoo_plan(self):
		"""The Odoo module's test plan: 10% by default, consultations 10%, medicines 25%, bed days 10%
		with pre-approval."""
		return make_contract(
			discount=0,
			patient_share=10,
			service_shares=[
				{"service_type": "Consultations", "patient_share_percentage": 10},
				{"service_type": "Pharmacy and Supplies", "patient_share_percentage": 25},
				{"service_type": "Rooms and Beds", "patient_share_percentage": 10, "requires_approval": 1},
			],
		)

	def lines(self):
		return [(CONSULTATION_ITEM, 1, 20000), (self.medicine, 10, 500), (BED_ITEM, 1, 100000)]

	def test_shares_by_service_type_and_approval(self):
		contract = self.odoo_plan()
		patient = make_patient(contract)

		# bed days need the company's approval number
		self.assertRaises(frappe.ValidationError, split_for_contract, invoice_with(patient, self.lines()).name)

		result = split_for_contract(invoice_with(patient, self.lines(), approval="APR-77").name)
		mine = frappe.get_doc("Sales Invoice", result["patient_invoice"])
		theirs = frappe.get_doc("Sales Invoice", result["contract_invoice"])
		self.assertEqual([flt(i.amount) for i in mine.items], [2000, 1250, 10000])
		self.assertEqual([flt(i.amount) for i in theirs.items], [18000, 3750, 90000])
		self.assertEqual(theirs.shifa_approval_number, "APR-77")

	def test_without_rows_the_contract_share_applies(self):
		contract = make_contract(discount=10, patient_share=20)
		result = split_for_contract(invoice_with(make_patient(contract), self.lines()).name)
		mine = frappe.get_doc("Sales Invoice", result["patient_invoice"])
		# every line: less 10%, then 20% to the patient
		self.assertEqual([flt(i.amount) for i in mine.items], [3600, 900, 18000])

	def test_items_requiring_approval(self):
		group = frappe.get_cached_value("Item", self.medicine, "item_group")
		contract = make_contract(
			discount=0, patient_share=0, approval_items=[{"applies_to": "Item Group", "item_group": group}]
		)
		patient = make_patient(contract)
		self.assertRaises(
			frappe.ValidationError, split_for_contract, invoice_with(patient, [(self.medicine, 1, 1000)]).name
		)
		# other services need none
		split_for_contract(invoice_with(patient, [(CONSULTATION_ITEM, 1, 20000)]).name)
		split_for_contract(invoice_with(patient, [(self.medicine, 1, 1000)], approval="A-1").name)

	def test_service_share_validation(self):
		self.assertRaises(
			frappe.ValidationError,
			make_contract,
			service_shares=[{"service_type": "Laboratory", "patient_share_percentage": 120}],
		)
		self.assertRaises(
			frappe.ValidationError,
			make_contract,
			service_shares=[{"service_type": "Laboratory"}, {"service_type": "Laboratory"}],
		)
