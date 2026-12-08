import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt, nowdate

from shifa.accounts.contracts import CONTRACT_SHARE, PATIENT_SHARE, split_for_contract
from shifa.accounts.payments import ensure_customer
from shifa.setup.outpatient import CONSULTATION_ITEM, setup_outpatient
from shifa.shifa.report.contract_claims.contract_claims import execute as contract_claims


def make_contract(discount=10, patient_share=20, **extra):
	customer = frappe.get_doc(
		{
			"doctype": "Customer",
			"customer_name": f"شركة نفط {frappe.generate_hash(length=4)}",
			"customer_type": "Company",
			"customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}, "name"),
			"territory": frappe.db.get_value("Territory", {"is_group": 0}, "name"),
		}
	).insert(ignore_permissions=True)
	return frappe.get_doc(
		{
			"doctype": "Payer Contract",
			"contract_name": customer.customer_name,
			"customer": customer.name,
			"discount_percentage": discount,
			"patient_share_percentage": patient_share,
			**extra,
		}
	).insert(ignore_permissions=True)


def make_patient(contract=None, mobile=None):
	return frappe.get_doc(
		{
			"doctype": "Patient",
			"first_name": f"منتسب {frappe.generate_hash(length=4)}",
			"sex": "Male",
			"mobile": mobile,
			"shifa_payer_contract": contract.name if contract else None,
			"shifa_member_id": "EMP-77" if contract else None,
		}
	).insert(ignore_permissions=True)


def draft_invoice(patient, amount=100000):
	return frappe.get_doc(
		{
			"doctype": "Sales Invoice",
			"company": frappe.db.get_value("Company", {}, "name"),
			"customer": ensure_customer(patient.name),
			"patient": patient.name,
			"posting_date": nowdate(),
			"due_date": nowdate(),
			"items": [{"item_code": CONSULTATION_ITEM, "qty": 1, "rate": amount}],
		}
	).insert(ignore_permissions=True)


class TestPayerContracts(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_outpatient()

	def test_split_applies_discount_then_shares(self):
		contract = make_contract(discount=10, patient_share=20)
		invoice = draft_invoice(make_patient(contract), 100000)
		result = split_for_contract(invoice.name)

		mine = frappe.get_doc("Sales Invoice", result["patient_invoice"])
		theirs = frappe.get_doc("Sales Invoice", result["contract_invoice"])
		# 100,000 less 10% = 90,000: patient pays 20% = 18,000, company 72,000.
		self.assertEqual(flt(mine.grand_total), 18000)
		self.assertEqual(flt(theirs.grand_total), 72000)
		self.assertEqual(theirs.customer, contract.customer)
		self.assertEqual(mine.shifa_contract_role, PATIENT_SHARE)
		self.assertEqual(theirs.shifa_contract_role, CONTRACT_SHARE)
		self.assertEqual(mine.shifa_contract_pair, theirs.name)
		self.assertEqual(theirs.shifa_contract_pair, mine.name)
		self.assertFalse(theirs.items[0].reference_dt)

	def test_split_patient_with_contact(self):
		# A patient with a mobile has a Contact on their customer; it must not follow the
		# company's share, which ERPNext refused ("Contact does not belong to ...").
		contract = make_contract()
		invoice = draft_invoice(make_patient(contract, mobile="07801239876"))
		result = split_for_contract(invoice.name)
		theirs = frappe.get_doc("Sales Invoice", result["contract_invoice"])
		self.assertEqual(theirs.customer, contract.customer)
		if invoice.contact_person:
			self.assertNotEqual(theirs.contact_person, invoice.contact_person)

	def test_cannot_split_twice_or_without_contract(self):
		invoice = draft_invoice(make_patient(make_contract()))
		split_for_contract(invoice.name)
		self.assertRaises(frappe.ValidationError, split_for_contract, invoice.name)
		cash = draft_invoice(make_patient())
		self.assertRaises(frappe.ValidationError, split_for_contract, cash.name)

	def test_expired_contract_refused(self):
		contract = make_contract(valid_from=add_days(nowdate(), -60), valid_to=add_days(nowdate(), -1))
		invoice = draft_invoice(make_patient(contract))
		self.assertRaises(frappe.ValidationError, split_for_contract, invoice.name)

	def test_bad_percentage_rejected(self):
		self.assertRaises(frappe.ValidationError, make_contract, patient_share=150)

	def test_claims_report(self):
		contract = make_contract(discount=0, patient_share=25)
		patient = make_patient(contract)
		result = split_for_contract(draft_invoice(patient, 40000).name)
		for name in result.values():
			frappe.get_doc("Sales Invoice", name).submit()

		_cols, rows, _m, _c, summary = contract_claims({"contract": contract.name})
		self.assertEqual(len(rows), 1)
		self.assertEqual(rows[0].claimed, 30000)
		self.assertEqual(rows[0].patient_paid, 10000)
		self.assertEqual(rows[0].member_id, "EMP-77")
		self.assertEqual(rows[0].outstanding, 30000)
		self.assertEqual(summary[1]["value"], 30000)
