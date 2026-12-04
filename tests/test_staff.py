import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils.password import check_password

from shifa.setup.staff import STAFF_PROFILES, create_staff_user, reset_staff_password, setup_staff_profiles


def unique_username():
	return f"staff.{frappe.generate_hash(length=6).lower()}"


class TestStaffAccounts(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		setup_staff_profiles()

	def test_every_job_has_a_profile_with_existing_roles(self):
		for profile, roles in STAFF_PROFILES.items():
			self.assertTrue(frappe.db.exists("Role Profile", profile), profile)
			for role in roles:
				self.assertTrue(frappe.db.exists("Role", role), f"{profile}: {role}")
			saved = {r.role for r in frappe.get_doc("Role Profile", profile).roles}
			self.assertEqual(saved, set(roles))

	def test_hospital_changes_to_a_profile_are_kept(self):
		doc = frappe.get_doc("Role Profile", "كاشير")
		doc.append("roles", {"role": "Stock User"})
		doc.save()
		setup_staff_profiles()
		self.assertIn("Stock User", {r.role for r in frappe.get_doc("Role Profile", "كاشير").roles})

	def test_staff_member_logs_in_with_username(self):
		username = unique_username()
		result = create_staff_user("علي حسن", username, "فني مختبر", mobile=None)
		self.assertEqual(result["login"], username)
		user = frappe.get_doc("User", result["user"])
		self.assertEqual(user.username, username)
		self.assertEqual(user.user_type, "System User")
		self.assertEqual(user.first_name, "علي")
		roles = {r.role for r in user.roles}
		self.assertIn("Laboratory User", roles)
		self.assertNotIn("System Manager", roles)
		self.assertNotIn("Accounts User", roles)
		self.assertTrue(frappe.db.get_single_value("System Settings", "allow_login_using_user_name"))
		self.assertEqual(check_password(user.name, result["password"]), user.name)

	def test_doctor_login_is_linked_to_practitioner(self):
		practitioner = frappe.get_doc(
			{"doctype": "Healthcare Practitioner", "first_name": f"د. {frappe.generate_hash(length=4)}"}
		).insert(ignore_permissions=True)
		result = create_staff_user("سارة كاظم", unique_username(), "طبيب", practitioner=practitioner.name)
		self.assertEqual(frappe.db.get_value("Healthcare Practitioner", practitioner.name, "user_id"), result["user"])
		self.assertIn("Physician", frappe.get_roles(result["user"]))

	def test_bad_or_taken_username_is_refused(self):
		username = unique_username()
		create_staff_user("موظف أول", username, "كاشير")
		self.assertRaises(frappe.ValidationError, create_staff_user, "موظف ثاني", username, "كاشير")
		self.assertRaises(frappe.ValidationError, create_staff_user, "موظف", "علي", "كاشير")

	def test_new_password_replaces_the_old_one(self):
		first = create_staff_user("حيدر جاسم", unique_username(), "ممرض")
		second = reset_staff_password(first["user"])
		self.assertNotEqual(first["password"], second["password"])
		self.assertEqual(check_password(first["user"], second["password"]), first["user"])
		self.assertRaises(frappe.AuthenticationError, check_password, first["user"], first["password"])

	def test_only_system_manager_adds_staff(self):
		result = create_staff_user("زينب علي", unique_username(), "موظف استقبال")
		frappe.set_user(result["user"])
		try:
			self.assertRaises(frappe.PermissionError, create_staff_user, "x", unique_username(), "مدير المستشفى")
			self.assertRaises(frappe.PermissionError, reset_staff_password, "Administrator")
		finally:
			frappe.set_user("Administrator")

	def test_each_job_can_do_its_daily_work(self):
		daily_work = {
			"موظف استقبال": ["Patient", "Patient Appointment"],
			"كاشير": ["Sales Invoice", "Payment Entry"],
			"طبيب": ["Patient Encounter", "Vital Signs"],
			"ممرض": ["Vital Signs", "Emergency Record", "Inpatient Record"],
			"فني مختبر": ["Lab Test", "Sample Collection"],
			"فني أشعة": ["Observation"],
			"صيدلاني": ["Sales Invoice", "Stock Entry"],
			"أمين مخزن": ["Stock Entry", "Purchase Receipt"],
			"محاسب": ["Journal Entry", "Payment Entry"],
			"موارد بشرية": ["Employee", "Salary Slip"],
		}
		for profile, doctypes in daily_work.items():
			user = create_staff_user("موظف تجربة", unique_username(), profile)["user"]
			for doctype in doctypes:
				self.assertTrue(
					frappe.has_permission(doctype, "create", user=user), f"{profile} cannot create {doctype}"
				)
		reception = create_staff_user("موظف تجربة", unique_username(), "موظف استقبال")["user"]
		self.assertFalse(frappe.has_permission("Journal Entry", "read", user=reception))
		self.assertFalse(frappe.has_permission("Salary Slip", "read", user=reception))
