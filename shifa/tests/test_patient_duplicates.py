import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import nowdate

from shifa.accounts.payments import ensure_customer
from shifa.reception.duplicates import find_duplicates, merge_patients, normalize_name
from shifa.setup.outpatient import APPOINTMENT_TYPES, CONSULTATION_ITEM, setup_outpatient
from shifa.setup.patient_fields import setup_patient_fields
from shifa.setup.staff import create_staff_user, setup_staff_profiles
from shifa.tests.test_staff import unique_username


def patient(**values):
	tag = values.pop("tag", frappe.generate_hash(length=4))
	doc = frappe.get_doc(
		{
			"doctype": "Patient",
			"first_name": "علي",
			"middle_name": "حسين",
			"last_name": f"كاظم الموسوي {tag}",
			"sex": "Male",
			"shifa_mother_name": "فاطمة جاسم محمد",
			**values,
		}
	)
	doc.insert(ignore_permissions=True)
	return doc


class TestPatientDuplicates(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_patient_fields()
		setup_outpatient()
		setup_staff_profiles()

	def setUp(self):
		frappe.set_user("Administrator")

	def test_arabic_normalisation(self):
		self.assertEqual(normalize_name("  أحمد   إبراهيم "), normalize_name("احمد ابراهيم"))
		self.assertEqual(normalize_name("فاطمة"), normalize_name("فاطمه"))
		self.assertEqual(normalize_name("مصطفى"), normalize_name("مصطفي"))
		self.assertEqual(normalize_name("مُحَمَّد"), normalize_name("محمد"))
		self.assertEqual(normalize_name("لؤي"), normalize_name("لوي"))

	def test_duplicate_detection_is_arabic_aware(self):
		# the Odoo module's case: the mother's name written with haa instead of taa marbuta
		tag = frappe.generate_hash(length=4)
		first = patient(tag=tag)
		second = patient(tag=tag, shifa_mother_name="فاطمه جاسم محمد")
		third = patient(tag=tag, shifa_mother_name="زينب علي")
		found = find_duplicates(second.patient_name, second.shifa_mother_name, exclude=second.name)
		self.assertIn(first.name, found)
		self.assertNotIn(third.name, found)
		# same name and birth date, or the same mobile with the same first name
		dob = patient(tag=tag + "d", dob="1990-01-01", shifa_mother_name=None)
		self.assertIn(dob.name, find_duplicates(dob.patient_name.replace("علي", "على"), dob="1990-01-01"))
		phone = patient(tag=frappe.generate_hash(length=4), mobile="07701234599", shifa_mother_name=None)
		self.assertIn(phone.name, find_duplicates("علي جاسم", mobile="+964 770 123 4599"))
		self.assertNotIn(phone.name, find_duplicates("حسن جاسم", mobile="07701234599"))

	def test_merge_moves_records(self):
		tag = frappe.generate_hash(length=4)
		master = patient(tag=tag, dob="1990-01-01")
		duplicate = patient(tag=tag + "x", mobile="07701239911", shifa_national_id="200511223344", shifa_mother_name=None)
		master_customer = ensure_customer(master.name)
		duplicate_customer = ensure_customer(duplicate.name)
		appointment = frappe.get_doc(
			{
				"doctype": "Patient Appointment",
				"patient": duplicate.name,
				"practitioner": frappe.get_doc(
					{"doctype": "Healthcare Practitioner", "first_name": f"د. {tag}"}
				).insert(ignore_permissions=True).name,
				"appointment_type": APPOINTMENT_TYPES[0][0],
				"appointment_date": nowdate(),
				"appointment_time": "11:00:00",
				"duration": 15,
				"company": frappe.db.get_value("Company", {}, "name"),
			}
		)
		appointment.flags.ignore_mandatory = True
		appointment.insert(ignore_permissions=True)
		invoice = frappe.get_doc(
			{
				"doctype": "Sales Invoice",
				"company": frappe.db.get_value("Company", {}, "name"),
				"customer": duplicate_customer,
				"patient": duplicate.name,
				"due_date": nowdate(),
				"items": [{"item_code": CONSULTATION_ITEM, "qty": 1, "rate": 10000}],
			}
		).insert(ignore_permissions=True)

		# only a Healthcare Administrator merges files
		nurse = create_staff_user("ممرض دمج", unique_username(), "ممرض")["user"]
		frappe.set_user(nurse)
		self.assertRaises(frappe.PermissionError, merge_patients, master.name, duplicate.name)
		frappe.set_user("Administrator")

		merge_patients(master.name, duplicate.name)
		self.assertFalse(frappe.db.exists("Patient", duplicate.name))
		self.assertEqual(frappe.db.get_value("Patient Appointment", appointment.name, "patient"), master.name)
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice.name, "patient"), master.name)
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice.name, "customer"), master_customer)
		self.assertFalse(frappe.db.exists("Customer", duplicate_customer))
		kept = frappe.get_doc("Patient", master.name)
		# completed with what only the other file knew
		self.assertEqual(kept.shifa_national_id, "200511223344")
		self.assertEqual(kept.mobile, "07701239911")
		self.assertEqual(str(kept.dob), "1990-01-01")
		self.assertRaises(frappe.ValidationError, merge_patients, master.name, master.name)
