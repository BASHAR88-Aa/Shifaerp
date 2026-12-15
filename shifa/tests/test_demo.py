import frappe
from frappe.tests import IntegrationTestCase

from shifa.setup.demo import DOCTORS, STAFF, check_demo_site, start_demo


class TestDemoHospital(IntegrationTestCase):
	def test_refused_on_a_site_with_patients(self):
		frappe.get_doc({"doctype": "Patient", "first_name": f"حقيقي {frappe.generate_hash(length=4)}", "sex": "Male"}).insert(
			ignore_permissions=True
		)
		self.assertRaises(frappe.ValidationError, check_demo_site)
		self.assertRaises(frappe.ValidationError, start_demo)

	def test_only_the_system_manager_loads_it(self):
		frappe.set_user("Guest")
		try:
			self.assertRaises(frappe.PermissionError, start_demo)
		finally:
			frappe.set_user("Administrator")

	def test_every_login_has_a_job_that_exists(self):
		jobs = {job for _name, _login, job in STAFF} | {"طبيب"}
		for job in jobs:
			self.assertTrue(frappe.db.exists("Role Profile", job), job)
		logins = [login for *_rest, login in DOCTORS if login] + [login for _n, login, _j in STAFF]
		self.assertEqual(len(logins), len(set(logins)))
