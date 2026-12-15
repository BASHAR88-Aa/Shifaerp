import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import nowdate

from shifa.reception.visit import bill_visit, get_visit
from shifa.setup.outpatient import APPOINTMENT_TYPES, CONSULTATION_ITEM, setup_outpatient
from shifa.tests.test_outpatient import make_patient


class TestPatientVisit(IntegrationTestCase):
	def test_the_day_in_order_with_the_money(self):
		from shifa.accounts.fees import make_fee_invoice
		from shifa.accounts.payments import receive_payment

		setup_outpatient()
		company = frappe.db.get_value("Company", {}, "name")
		practitioner = frappe.get_doc(
			{
				"doctype": "Healthcare Practitioner",
				"first_name": f"د. {frappe.generate_hash(length=4)}",
				"op_consulting_charge_item": CONSULTATION_ITEM,
				"op_consulting_charge": 25000,
			}
		).insert(ignore_permissions=True)
		patient = make_patient(f"زيارة {frappe.generate_hash(length=4)}")
		appointment = frappe.get_doc(
			{
				"doctype": "Patient Appointment",
				"patient": patient.name,
				"practitioner": practitioner.name,
				"appointment_type": APPOINTMENT_TYPES[0][0],
				"appointment_date": nowdate(),
				"appointment_time": "12:00:00",
				"duration": 15,
				"company": company,
			}
		)
		appointment.flags.ignore_mandatory = True
		appointment.insert(ignore_permissions=True)

		visit = get_visit(patient.name)
		self.assertEqual([e["kind"] for e in visit["events"]], ["appointment"])
		# the consultation is still to be billed
		self.assertTrue(visit["unbilled"])

		invoice = frappe.get_doc("Sales Invoice", bill_visit(patient.name))
		self.assertEqual([i.item_code for i in invoice.items], [CONSULTATION_ITEM])
		invoice.delete()

		invoice = frappe.get_doc("Sales Invoice", make_fee_invoice(appointment.name))
		invoice.submit()
		receive_payment(patient.name, 25000, company, "Cash", sales_invoice=invoice.name)
		visit = get_visit(patient.name)
		self.assertEqual((visit["billed"], visit["paid"], visit["owed"]), (25000, 25000, 0))
		self.assertEqual([e["kind"] for e in visit["events"]][-2:], ["invoice", "payment"])
		self.assertFalse(visit["unbilled"])
		self.assertRaises(frappe.ValidationError, bill_visit, patient.name)
