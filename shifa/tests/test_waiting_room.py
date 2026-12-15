import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import nowdate

from shifa.reception.queue import get_queue
from shifa.setup.outpatient import APPOINTMENT_TYPES, CONSULTATION_ITEM, setup_outpatient
from shifa.tests.test_outpatient import make_patient


class TestWaitingRoom(IntegrationTestCase):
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

	def check_in(self, first_name, time):
		appointment = frappe.get_doc(
			{
				"doctype": "Patient Appointment",
				"patient": make_patient(f"{first_name} {frappe.generate_hash(length=4)}").name,
				"practitioner": self.practitioner.name,
				"appointment_type": APPOINTMENT_TYPES[0][0],
				"appointment_date": nowdate(),
				"appointment_time": time,
				"duration": 15,
				"company": self.company,
			}
		)
		appointment.flags.ignore_mandatory = True
		appointment.insert(ignore_permissions=True)
		appointment.status = "Checked In"
		appointment.save(ignore_permissions=True)
		return appointment

	def board(self):
		return next(d for d in get_queue()["doctors"] if d["practitioner"] == self.practitioner.name)

	def test_numbers_and_who_is_with_the_doctor(self):
		first = self.check_in("حسين", "11:00:00")
		second = self.check_in("فاطمة", "11:15:00")
		# one patient per slot used to make everyone number 1
		self.assertEqual(second.position_in_queue, first.position_in_queue + 1)

		board = self.board()
		self.assertIsNone(board["current"])
		self.assertEqual([w["name"] for w in board["waiting"]], ["حسين", "فاطمة"])

		# the doctor opens the first visit: Healthcare closes the appointment, the screen calls them in
		encounter = frappe.get_doc(
			{
				"doctype": "Patient Encounter",
				"patient": first.patient,
				"practitioner": self.practitioner.name,
				"appointment": first.name,
				"appointment_type": first.appointment_type,
				"encounter_date": nowdate(),
				"company": self.company,
			}
		)
		encounter.flags.ignore_mandatory = True
		encounter.insert(ignore_permissions=True)
		board = self.board()
		self.assertEqual(board["current"], {"number": first.position_in_queue, "name": "حسين"})
		self.assertEqual([w["name"] for w in board["waiting"]], ["فاطمة"])

	def test_patients_and_portal_users_cannot_read_it(self):
		frappe.set_user("Guest")
		try:
			self.assertRaises(frappe.PermissionError, get_queue)
		finally:
			frappe.set_user("Administrator")
