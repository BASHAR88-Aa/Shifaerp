import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import now_datetime

from shifa.setup.clinical_documents import CERTIFICATE_PRINT_FORMAT, setup_clinical_documents
from shifa.setup.staff import create_staff_user, setup_staff_profiles
from shifa.tests.test_accounts import make_patient, make_practitioner
from shifa.tests.test_consent import make_encounter, render
from shifa.tests.test_staff import unique_username


class TestMedicalCertificate(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_clinical_documents()
		cls.practitioner = make_practitioner()

	def certificate(self, certificate_type, **values):
		return frappe.get_doc(
			{
				"doctype": "Medical Certificate",
				"certificate_type": certificate_type,
				"patient": values.pop("patient", None) or make_patient().name,
				"practitioner": self.practitioner.name,
				**values,
			}
		).insert(ignore_permissions=True)

	def test_sick_leave_needs_its_dates_and_counts_the_days(self):
		leave = self.certificate("Sick Leave")
		self.assertRaises(frappe.ValidationError, leave.submit)
		leave.reload()
		leave.update({"leave_from": "2026-12-01", "leave_to": "2026-12-05"})
		leave.save()
		self.assertEqual(leave.leave_days, 5)
		leave.submit()
		self.assertTrue(leave.name.startswith("MC-"))
		self.assertEqual(len(leave.verification_code), 8)
		self.assertEqual(leave.issued_by, "Administrator")

		html = render(leave)
		self.assertIn(leave.verification_code, html)
		self.assertIn('dir="rtl"', html)

		# an issued document cannot be changed
		leave.reload()
		leave.leave_to = "2026-12-20"
		self.assertRaises(frappe.ValidationError, leave.save)

	def test_leave_must_end_after_it_starts(self):
		with self.assertRaises(frappe.ValidationError):
			self.certificate("Sick Leave", leave_from="2026-12-05", leave_to="2026-12-01")

	def test_each_type_asks_for_its_own_details(self):
		required = {
			"Referral": {"referred_to": "Baghdad Teaching Hospital", "referral_reason": "Cardiac catheterisation"},
			"Birth Notification": {"birth_datetime": now_datetime(), "baby_gender": "Female"},
			"Death Notification": {"death_datetime": now_datetime(), "death_cause_immediate": "Cardiac arrest"},
		}
		for certificate_type, values in required.items():
			doc = self.certificate(certificate_type)
			self.assertRaises(frappe.ValidationError, doc.submit)
			doc.reload()
			doc.update(values)
			doc.submit()
			self.assertEqual(doc.docstatus, 1, certificate_type)
			html = render(doc)
			self.assertIn(doc.verification_code, html)
		self.assertEqual(self.certificate("Fitness Certificate").docstatus, 0)

	def test_filled_from_the_encounter(self):
		patient = make_patient()
		encounter = make_encounter(patient, self.practitioner)
		doc = frappe.get_doc(
			{"doctype": "Medical Certificate", "certificate_type": "Medical Report", "patient_encounter": encounter.name}
		)
		# the patient and doctor come from the encounter
		doc.insert(ignore_permissions=True)
		self.assertEqual((doc.patient, doc.practitioner), (patient.name, self.practitioner.name))
		self.assertEqual(frappe.get_meta("Medical Certificate").default_print_format, CERTIFICATE_PRINT_FORMAT)
		with self.assertRaises(frappe.ValidationError):
			self.certificate("Medical Report", patient_encounter=encounter.name)

	def test_who_issues_and_who_prints(self):
		setup_staff_profiles()
		doctor = create_staff_user("طبيب تجربة", unique_username(), "طبيب")["user"]
		nurse = create_staff_user("ممرض تجربة", unique_username(), "ممرض")["user"]
		pharmacist = create_staff_user("صيدلاني تجربة", unique_username(), "صيدلاني")["user"]
		for doctype in ("Medical Certificate", "Patient Consent"):
			self.assertTrue(frappe.has_permission(doctype, "submit", user=doctor), doctype)
		self.assertTrue(frappe.has_permission("Patient Consent", "submit", user=nurse))
		self.assertFalse(frappe.has_permission("Medical Certificate", "create", user=nurse))
		self.assertTrue(frappe.has_permission("Medical Certificate", "print", user=nurse))
		self.assertFalse(frappe.has_permission("Drug Interaction", "write", user=doctor))
		self.assertTrue(frappe.has_permission("Drug Interaction", "read", user=pharmacist))
