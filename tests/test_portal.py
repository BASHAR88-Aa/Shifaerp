import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, nowdate
from frappe.utils.password import check_password

from shifa.portal import create_portal_access, get_portal_data, get_result_html
from shifa.setup.outpatient import APPOINTMENT_TYPES, setup_outpatient
from shifa.setup.radiology import EXAMS, setup_radiology


def company():
	return frappe.db.get_value("Company", {}, "name")


def make_patient(mobile=None):
	return frappe.get_doc(
		{
			"doctype": "Patient",
			"first_name": f"مريض {frappe.generate_hash(length=4)}",
			"sex": "Female",
			"mobile": mobile,
			"invite_user": 0,
		}
	).insert(ignore_permissions=True)


def random_mobile():
	return "077" + str(frappe.utils.random_string(8).encode().hex())[:8].translate(str.maketrans("abcdef", "123456"))


def imaging(patient, status="Final", result="الرئتان سليمتان"):
	obs = frappe.get_doc(
		{"doctype": "Observation", "observation_template": EXAMS[0][0], "patient": patient.name, "company": company()}
	).insert(ignore_permissions=True)
	obs.db_set({"status": status, "result": result})
	return obs


class TestPatientPortal(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_radiology()
		setup_outpatient()

	def tearDown(self):
		frappe.set_user("Administrator")

	def test_access_with_mobile_and_reset(self):
		mobile = random_mobile()
		patient = make_patient(mobile)
		access = create_portal_access(patient.name)
		self.assertEqual(access["login"], mobile)
		user = frappe.get_doc("User", access["user"])
		self.assertEqual(user.user_type, "Website User")
		self.assertIn("Patient", [r.role for r in user.roles])
		self.assertEqual(frappe.db.get_value("Patient", patient.name, "user_id"), user.name)
		check_password(user.name, access["password"])
		self.assertTrue(frappe.db.get_single_value("System Settings", "allow_login_using_mobile_number"))

		again = create_portal_access(patient.name)
		self.assertEqual(again["user"], user.name)
		self.assertNotEqual(again["password"], access["password"])
		check_password(user.name, again["password"])

	def test_needs_mobile_or_email(self):
		self.assertRaises(frappe.ValidationError, create_portal_access, make_patient().name)

	def test_patient_sees_only_own_released_results(self):
		patient = make_patient(random_mobile())
		user = create_portal_access(patient.name)["user"]
		released = imaging(patient)
		pending = imaging(patient, status="Preliminary")
		stranger = imaging(make_patient(random_mobile()))

		practitioner = frappe.get_doc({"doctype": "Healthcare Practitioner", "first_name": "د. نور"}).insert(
			ignore_permissions=True
		)
		appointment = frappe.get_doc(
			{
				"doctype": "Patient Appointment",
				"patient": patient.name,
				"practitioner": practitioner.name,
				"appointment_type": APPOINTMENT_TYPES[0][0],
				"appointment_date": add_days(nowdate(), 2),
				"appointment_time": "10:00:00",
				"duration": 15,
				"company": company(),
			}
		)
		appointment.flags.ignore_mandatory = True
		appointment.insert(ignore_permissions=True)

		frappe.set_user(user)
		data = get_portal_data()
		self.assertEqual([a.name for a in data.upcoming], [appointment.name])
		self.assertEqual([r.name for r in data.results], [released.name])

		html = get_result_html("Observation", released.name)
		self.assertIn("الرئتان سليمتان", html)
		self.assertRaises(frappe.PermissionError, get_result_html, "Observation", pending.name)
		self.assertRaises(frappe.PermissionError, get_result_html, "Observation", stranger.name)
		self.assertRaises(frappe.PermissionError, get_result_html, "Sales Invoice", released.name)

	def test_portal_page_renders(self):
		from frappe.website.serve import get_response

		patient = make_patient(random_mobile())
		user = create_portal_access(patient.name)["user"]
		imaging(patient)
		frappe.set_user(user)
		response = get_response("my-health")
		self.assertEqual(response.status_code, 200)
		body = response.get_data(as_text=True)
		self.assertIn(EXAMS[0][0], body)
		self.assertIn(patient.patient_name, body)

		frappe.set_user("Guest")
		self.assertIn(get_response("my-health").status_code, (301, 302))

	def test_only_patients_land_on_portal(self):
		from shifa.portal import get_website_user_home_page

		user = create_portal_access(make_patient(random_mobile()).name)["user"]
		self.assertEqual(get_website_user_home_page(user), "my-health")
		self.assertNotEqual(get_website_user_home_page("Administrator"), "my-health")
