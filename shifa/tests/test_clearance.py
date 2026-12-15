import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import nowdate

from shifa.accounts.clearance import emergency_record as close_emergency
from shifa.accounts.clearance import inpatient_record as discharge
from shifa.accounts.clearance import patient_balance
from shifa.accounts.payments import receive_payment
from shifa.setup.clearance import setup_clearance
from shifa.setup.emergency import setup_emergency
from shifa.setup.outpatient import setup_outpatient
from shifa.tests.test_accounts import company, make_invoice, make_patient, make_practitioner


class TestClearance(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_outpatient()
		setup_emergency()
		setup_clearance()
		frappe.db.set_single_value("Shifa Settings", "clearance_before_discharge", 1)

	def admitted(self, patient):
		record = frappe.get_doc(
			{"doctype": "Inpatient Record", "patient": patient.name, "company": company(), "scheduled_date": nowdate(), "expected_length_of_stay": 1}
		).insert(ignore_permissions=True)
		frappe.db.set_value("Inpatient Record", record.name, "status", "Admitted")
		record.reload()
		return record

	def test_discharge_waits_for_payment(self):
		patient = make_patient()
		make_invoice(patient, make_practitioner(), 40000)
		self.assertEqual(patient_balance(patient.name, company()), 40000)

		record = self.admitted(patient)
		record.status = "Discharged"
		self.assertRaises(frappe.ValidationError, discharge, record)

		receive_payment(patient.name, 40000, company())
		self.assertEqual(patient_balance(patient.name, company()), 0)
		discharge(record)

	def test_manager_lets_the_patient_leave_with_a_balance(self):
		patient = make_patient()
		make_invoice(patient, make_practitioner(), 15000)
		record = self.admitted(patient)
		record.status = "Discharged"
		record.shifa_leave_with_balance = 1

		frappe.set_user("Administrator")
		discharge(record)
		self.assertEqual(record.shifa_balance_approved_by, "Administrator")

		user = frappe.get_doc(
			{"doctype": "User", "email": f"nurse-{frappe.generate_hash(length=5)}@test.local", "first_name": "ممرضة", "roles": [{"role": "Nursing User"}]}
		).insert(ignore_permissions=True)
		record.shifa_balance_approved_by = None
		frappe.set_user(user.name)
		try:
			self.assertRaises(frappe.PermissionError, discharge, record)
		finally:
			frappe.set_user("Administrator")

	def test_switched_off(self):
		patient = make_patient()
		make_invoice(patient, make_practitioner(), 10000)
		record = self.admitted(patient)
		record.status = "Discharged"
		frappe.db.set_single_value("Shifa Settings", "clearance_before_discharge", 0)
		try:
			discharge(record)
		finally:
			frappe.db.set_single_value("Shifa Settings", "clearance_before_discharge", 1)

	def test_emergency_visit_billed_before_going_home(self):
		from shifa.tests.test_emergency_radiology import emergency_record

		patient = make_patient()
		record = emergency_record(patient)
		self.assertTrue(record.consultation_item)
		record.status = "Closed"
		record.disposition = "Discharged"
		self.assertRaises(frappe.ValidationError, close_emergency, record)

		# admitted to a ward: settled at discharge from the ward
		record.disposition = "Admitted"
		close_emergency(record)

		# billed and paid: free to go
		record.disposition = "Discharged"
		invoice = frappe.get_doc("Sales Invoice", record.create_sales_invoice())
		invoice.submit()
		receive_payment(patient.name, invoice.grand_total, company(), sales_invoice=invoice.name)
		close_emergency(record)
