import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt, nowdate

from shifa.accounts.fees import make_fee_invoice
from shifa.accounts.surcharge import is_night_or_friday, settings
from shifa.setup.outpatient import APPOINTMENT_TYPES, CONSULTATION_ITEM, setup_outpatient
from shifa.tests.test_outpatient import make_patient

FEE = 25000


class TestNightSurcharge(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_outpatient()
		cls.company = frappe.db.get_value("Company", {}, "name")
		cls.practitioner = frappe.get_doc(
			{
				"doctype": "Healthcare Practitioner",
				"first_name": f"د. ليلي {frappe.generate_hash(length=4)}",
				"op_consulting_charge_item": CONSULTATION_ITEM,
				"op_consulting_charge": FEE,
			}
		).insert(ignore_permissions=True)

	def setUp(self):
		# the Odoo module's test: 20% between 22:00 and 07:00, Fridays off
		for field, value in {
			"night_surcharge_percentage": 20,
			"night_starts": "22:00:00",
			"night_ends": "07:00:00",
			"friday_surcharge": 0,
			"surcharge_consultations": 1,
			"surcharge_emergency": 1,
		}.items():
			frappe.db.set_single_value("Shifa Settings", field, value)

	def tearDown(self):
		frappe.db.set_single_value("Shifa Settings", "night_surcharge_percentage", 0)

	def appointment(self, date, time):
		doc = frappe.get_doc(
			{
				"doctype": "Patient Appointment",
				"patient": make_patient(f"ليلي {frappe.generate_hash(length=4)}").name,
				"practitioner": self.practitioner.name,
				"appointment_type": APPOINTMENT_TYPES[0][0],
				"appointment_date": nowdate(),
				"appointment_time": "10:00:00",
				"duration": 15,
				"company": self.company,
			}
		)
		doc.flags.ignore_mandatory = True
		doc.insert(ignore_permissions=True)
		doc.db_set({"appointment_date": date, "appointment_time": time})
		return doc

	def fee(self, date, time):
		invoice = frappe.get_doc("Sales Invoice", make_fee_invoice(self.appointment(date, time).name))
		line = next(i for i in invoice.items if i.reference_dt == "Patient Appointment")
		return flt(line.rate), flt(line.shifa_surcharge_percentage)

	def test_window(self):
		config = settings()
		self.assertTrue(is_night_or_friday("2026-12-09 23:30:00", config))  # Wednesday night
		self.assertTrue(is_night_or_friday("2026-12-10 06:59:00", config))
		self.assertFalse(is_night_or_friday("2026-12-10 07:00:00", config))
		self.assertFalse(is_night_or_friday("2026-12-09 08:00:00", config))
		self.assertFalse(is_night_or_friday("2026-12-11 10:00:00", config))  # Friday, not ticked
		config.friday = 1
		self.assertTrue(is_night_or_friday("2026-12-11 10:00:00", config))
		config.starts = config.ends
		self.assertFalse(is_night_or_friday("2026-12-09 23:30:00", frappe._dict(config, friday=0)))

	def test_night_visit_fee_as_in_odoo(self):
		# 25,000 at 23:30 on a Wednesday is 30,000; at 08:00 it stays 25,000
		self.assertEqual(self.fee("2026-12-09", "23:30:00"), (30000, 20))
		self.assertEqual(self.fee("2026-12-09", "08:00:00"), (FEE, 0))

	def test_friday_and_switches(self):
		frappe.db.set_single_value("Shifa Settings", "friday_surcharge", 1)
		self.assertEqual(self.fee("2026-12-11", "10:00:00"), (30000, 20))
		frappe.db.set_single_value("Shifa Settings", "surcharge_consultations", 0)
		self.assertEqual(self.fee("2026-12-11", "10:00:00"), (FEE, 0))

	def test_raised_once(self):
		invoice = frappe.get_doc("Sales Invoice", make_fee_invoice(self.appointment("2026-12-09", "23:30:00").name))
		invoice.save()
		invoice.save()
		line = next(i for i in invoice.items if i.reference_dt == "Patient Appointment")
		self.assertEqual(flt(line.rate), 30000)
