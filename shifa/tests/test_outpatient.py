import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import nowdate

from shifa.setup.outpatient import APPOINTMENT_TYPES, CONSULTATION_ITEM, setup_outpatient
from shifa.shifa.report.daily_outpatient_register.daily_outpatient_register import execute


def make_patient(first_name, national_id=None):
	patient = frappe.new_doc("Patient")
	patient.first_name = first_name
	patient.sex = "Male"
	patient.shifa_national_id = national_id
	patient.shifa_governorate = "بغداد"
	patient.insert(ignore_permissions=True)
	return patient


class TestPatientNationalId(IntegrationTestCase):
	def test_arabic_digits_are_normalised(self):
		patient = make_patient("أحمد", "١٩٩٠١٢٣٤٥٦٧٨")
		self.assertEqual(patient.shifa_national_id, "199012345678")

	def test_wrong_length_rejected(self):
		self.assertRaises(frappe.ValidationError, make_patient, "علي", "12345")

	def test_duplicate_rejected(self):
		make_patient("حسين", "200011112222")
		self.assertRaises(frappe.ValidationError, make_patient, "حسن", "200011112222")

	def test_blank_allowed(self):
		patient = make_patient("زينب")
		self.assertIsNone(patient.shifa_national_id)


class TestPatientMobile(IntegrationTestCase):
	def make(self, mobile):
		patient = frappe.new_doc("Patient")
		patient.update({"first_name": f"موبايل {frappe.generate_hash(length=4)}", "sex": "Male", "mobile": mobile})
		return patient.insert(ignore_permissions=True)

	def test_forms_are_stored_as_07(self):
		for typed in ("07701234567", "٠٧٧٠١٢٣٤٥٦٧", "+9647701234567", "00964 770 123 4567", "7701234567"):
			self.assertEqual(self.make(typed).mobile, "07701234567", typed)

	def test_wrong_mobile_refused(self):
		for typed in ("123", "0770123456", "08801234567"):
			self.assertRaises(frappe.ValidationError, self.make, typed)


class TestDuplicatePatient(IntegrationTestCase):
	def make(self, first_name, mobile, last_name="العبيدي"):
		patient = frappe.new_doc("Patient")
		patient.update({"first_name": first_name, "last_name": last_name, "sex": "Male", "mobile": mobile})
		return patient.insert(ignore_permissions=True)

	def test_same_name_and_mobile_refused(self):
		name = f"جاسم {frappe.generate_hash(length=4)}"
		first = self.make(name, "07709998877")
		self.assertRaises(frappe.ValidationError, self.make, name, "07709998877")
		first.save()  # editing the existing file still works

	def test_family_sharing_a_mobile_allowed(self):
		self.make(f"أب {frappe.generate_hash(length=4)}", "07709998866")
		self.make(f"ابن {frappe.generate_hash(length=4)}", "07709998866")


class TestOutpatientSetup(IntegrationTestCase):
	def test_masters_created_and_idempotent(self):
		setup_outpatient()
		setup_outpatient()
		self.assertTrue(frappe.db.exists("Item", CONSULTATION_ITEM))
		for name, duration, _color in APPOINTMENT_TYPES:
			self.assertEqual(frappe.db.get_value("Appointment Type", name, "default_duration"), duration)
		self.assertEqual(
			frappe.db.get_single_value("Healthcare Settings", "op_consulting_charge_item"), CONSULTATION_ITEM
		)


class TestDailyOutpatientRegister(IntegrationTestCase):
	def test_register_lists_todays_appointments(self):
		setup_outpatient()
		company = frappe.db.get_value("Company", {}, "name")
		practitioner = frappe.get_doc(
			{
				"doctype": "Healthcare Practitioner",
				"first_name": "د. سارة",
				"op_consulting_charge_item": CONSULTATION_ITEM,
				"op_consulting_charge": 25000,
			}
		).insert(ignore_permissions=True)
		patient = make_patient("مريم")
		appointment = frappe.get_doc(
			{
				"doctype": "Patient Appointment",
				"patient": patient.name,
				"practitioner": practitioner.name,
				"appointment_type": APPOINTMENT_TYPES[0][0],
				"appointment_date": nowdate(),
				"appointment_time": "09:00:00",
				"duration": 15,
				"company": company,
			}
		)
		appointment.flags.ignore_mandatory = True
		appointment.insert(ignore_permissions=True)

		columns, rows, _message, _chart, summary = execute({"date": nowdate(), "practitioner": practitioner.name})
		self.assertEqual([r.appointment for r in rows], [appointment.name])
		self.assertEqual(rows[0].patient_name, patient.patient_name)
		self.assertEqual(summary[0]["value"], 1)
		self.assertIn("paid_amount", [c["fieldname"] for c in columns])


class TestBillConsultationFee(IntegrationTestCase):
	def test_fee_invoice_from_appointment(self):
		from shifa.accounts.fees import make_fee_invoice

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
		appointment = frappe.get_doc(
			{
				"doctype": "Patient Appointment",
				"patient": make_patient(f"كشفية {frappe.generate_hash(length=4)}").name,
				"practitioner": practitioner.name,
				"appointment_type": APPOINTMENT_TYPES[0][0],
				"appointment_date": nowdate(),
				"appointment_time": "10:00:00",
				"duration": 15,
				"company": company,
			}
		)
		appointment.flags.ignore_mandatory = True
		appointment.insert(ignore_permissions=True)

		invoice = frappe.get_doc("Sales Invoice", make_fee_invoice(appointment.name))
		self.assertEqual(invoice.patient, appointment.patient)
		self.assertEqual([(i.item_code, i.rate, i.reference_dn) for i in invoice.items], [(CONSULTATION_ITEM, 25000, appointment.name)])
		# the line carries the doctor, so Doctor Shares counts the fee
		self.assertEqual(invoice.items[0].practitioner, practitioner.name)
		# pressing the button again opens the same draft
		self.assertEqual(make_fee_invoice(appointment.name), invoice.name)

		# once paid, the daily register counts it against the appointment
		from shifa.accounts.payments import receive_payment

		invoice.submit()
		receive_payment(appointment.patient, 25000, company, "Cash", sales_invoice=invoice.name)
		_columns, rows, _message, _chart, summary = execute({"date": nowdate(), "practitioner": practitioner.name})
		self.assertEqual(rows[0].paid_amount, 25000)
		self.assertEqual(rows[0].ref_sales_invoice, invoice.name)
		self.assertEqual(summary[3]["value"], 25000)

		# a follow-up with the same doctor within the week is free
		from shifa.setup.outpatient import FREE_FOLLOW_UP_DAYS

		self.assertEqual(frappe.db.get_single_value("Healthcare Settings", "valid_days"), FREE_FOLLOW_UP_DAYS)
		follow_up = frappe.get_doc(
			{
				"doctype": "Patient Appointment",
				"patient": appointment.patient,
				"practitioner": practitioner.name,
				"appointment_type": APPOINTMENT_TYPES[1][0],
				"appointment_date": nowdate(),
				"appointment_time": "10:30:00",
				"duration": 10,
				"company": company,
			}
		)
		follow_up.flags.ignore_mandatory = True
		follow_up.insert(ignore_permissions=True)
		self.assertRaises(frappe.ValidationError, make_fee_invoice, follow_up.name)
