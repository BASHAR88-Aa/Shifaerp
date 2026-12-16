import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, nowdate

from shifa.reception.arrival import mark_arrived
from shifa.setup.outpatient import APPOINTMENT_TYPES, CONSULTATION_ITEM, setup_outpatient
from shifa.tests.test_outpatient import make_patient


class TestArrival(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_outpatient()
		cls.company = frappe.db.get_value("Company", {}, "name")
		cls.practitioner = frappe.get_doc(
			{
				"doctype": "Healthcare Practitioner",
				"first_name": f"د. {frappe.generate_hash(length=4)}",
				"op_consulting_charge_item": CONSULTATION_ITEM,
				"op_consulting_charge": 25000,
			}
		).insert(ignore_permissions=True)

	def book(self, date, time="09:15:00"):
		appointment = frappe.get_doc(
			{
				"doctype": "Patient Appointment",
				"patient": make_patient(f"قاسم {frappe.generate_hash(length=4)}").name,
				"practitioner": self.practitioner.name,
				"appointment_type": APPOINTMENT_TYPES[0][0],
				"appointment_date": date,
				"appointment_time": time,
				"duration": 15,
				"company": self.company,
			}
		)
		appointment.flags.ignore_mandatory = True
		appointment.insert(ignore_permissions=True)
		return appointment

	def test_arrives_on_the_booked_day(self):
		appointment = self.book(nowdate())
		result = mark_arrived(appointment.name)
		appointment.reload()
		self.assertEqual(appointment.status, "Checked In")
		self.assertIsNone(result["moved_from"])
		self.assertTrue(appointment.position_in_queue)

	def test_arrives_a_day_early(self):
		tomorrow = add_days(nowdate(), 1)
		appointment = self.book(tomorrow)
		result = mark_arrived(appointment.name)
		appointment.reload()
		self.assertEqual(appointment.status, "Checked In")
		self.assertEqual(getdate(appointment.appointment_date), getdate(nowdate()))
		self.assertEqual(getdate(result["moved_from"]), getdate(tomorrow))
		self.assertTrue(appointment.position_in_queue)

	def test_cancelled_cannot_arrive(self):
		appointment = self.book(nowdate(), "10:00:00")
		appointment.db_set("status", "Cancelled")
		self.assertRaises(frappe.ValidationError, mark_arrived, appointment.name)
