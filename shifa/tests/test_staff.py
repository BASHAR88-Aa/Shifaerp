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
		# the doctor sees their own appointments only ("My Patients Today")
		self.assertTrue(
			frappe.db.exists(
				"User Permission",
				{"user": result["user"], "allow": "Healthcare Practitioner", "for_value": practitioner.name},
			)
		)

	def test_practitioner_needs_a_doctor_login(self):
		practitioner = frappe.get_doc(
			{"doctype": "Healthcare Practitioner", "first_name": f"د. {frappe.generate_hash(length=4)}"}
		).insert(ignore_permissions=True)
		practitioner.user_id = "Administrator"
		self.assertRaises(frappe.ValidationError, practitioner.save)
		cashier = create_staff_user("كاشير تجربة", unique_username(), "كاشير")
		practitioner.user_id = cashier["user"]
		self.assertRaises(frappe.ValidationError, practitioner.save)

	def test_practitioner_with_a_login_is_not_taken_again(self):
		practitioner = frappe.get_doc(
			{"doctype": "Healthcare Practitioner", "first_name": f"د. {frappe.generate_hash(length=4)}"}
		).insert(ignore_permissions=True)
		create_staff_user("طبيب أول", unique_username(), "طبيب", practitioner=practitioner.name)
		self.assertRaises(
			frappe.ValidationError,
			create_staff_user,
			"طبيب ثاني",
			unique_username(),
			"طبيب",
			practitioner=practitioner.name,
		)

	def test_job_list_shows_hospital_jobs_only(self):
		from shifa.setup.staff import job_query

		jobs = [row[0] for row in job_query("Role Profile", "", "name", 0, 50, {})]
		self.assertEqual(set(jobs), {job for job in STAFF_PROFILES if frappe.db.exists("Role Profile", job)})
		self.assertEqual([row[0] for row in job_query("Role Profile", "طبيب", "name", 0, 50, {})][0], "طبيب")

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


class TestStaffPermissions(IntegrationTestCase):
	"""Each job opens the records its daily work picks from (found in a walk-through as each job)."""

	NEEDS = {
		"طبيب": ["Medication", "Lab Test Template", "Item", "Healthcare Settings", "Prescription Duration"],
		"موظف استقبال": ["Appointment Type", "Practitioner Schedule", "Healthcare Settings", "Healthcare Service Unit Type"],
		"ممرض": ["Healthcare Service Unit Type", "Price List", "Healthcare Settings"],
		"كاشير": ["Patient", "Patient Appointment", "Inpatient Record", "Healthcare Settings"],
		"صيدلاني": ["Batch", "Medication", "Patient"],
		"فني مختبر": ["Healthcare Settings", "Lab Test Template"],
	}

	def setUp(self):
		frappe.set_user("Administrator")
		setup_staff_profiles()

	def test_each_job_reads_what_it_picks_from(self):
		for profile, doctypes in self.NEEDS.items():
			user = create_staff_user(f"موظف {profile}", unique_username(), profile)["user"]
			for doctype in doctypes:
				self.assertTrue(frappe.has_permission(doctype, "read", user=user), f"{profile}: {doctype}")

	def test_jobs_run_their_reports(self):
		# Running a query report needs "report" on the doctype it reads, not only "read".
		for profile, doctype in (("كاشير", "Patient Appointment"), ("كاشير", "Inpatient Record"), ("صيدلاني", "Batch")):
			user = create_staff_user(f"موظف {profile}", unique_username(), profile)["user"]
			self.assertTrue(frappe.has_permission(doctype, "report", user=user), f"{profile}: {doctype}")

	def test_hospital_jobs_see_only_department_menus(self):
		from shifa.setup.staff import HOSPITAL_ONLY_JOBS, OFFICE_JOBS

		cashier = frappe.get_doc("User", create_staff_user("كاشير", unique_username(), "كاشير")["user"])
		self.assertIn("كاشير", HOSPITAL_ONLY_JOBS)
		self.assertEqual(cashier.module_profile, "كاشير")
		blocked = {row.module for row in cashier.block_modules}
		self.assertIn("Accounts", blocked)
		self.assertNotIn("Cashier", blocked)
		# what the cashier may open is still decided by roles
		self.assertTrue(frappe.has_permission("Sales Invoice", "create", user=cashier.name))
		accountant = frappe.get_doc("User", create_staff_user("محاسب", unique_username(), OFFICE_JOBS[0])["user"])
		self.assertFalse(accountant.block_modules)

	def test_ward_staff_discharge_and_doctor_writes_summary(self):
		# Discharging checks the stay's encounters and tests for unbilled ones, and the inpatient
		# record looks up its discharge summary; Healthcare gave that summary to no clinical role.
		nurse = create_staff_user("ممرض", unique_username(), "ممرض")["user"]
		for doctype in ("Patient Encounter", "Lab Test", "Discharge Summary"):
			self.assertTrue(frappe.has_permission(doctype, "select", user=nurse), doctype)
		doctor = create_staff_user("طبيب", unique_username(), "طبيب")["user"]
		for right in ("create", "write", "submit"):
			self.assertTrue(frappe.has_permission("Discharge Summary", right, user=doctor), right)

	def test_job_opens_records_in_its_own_menu(self):
		from shifa.boot import JOB_SHELLS, use_job_shell

		bootinfo = frappe._dict(
			module_sidebars={
				"Reception": {"items": [{"link_type": "DocType", "link_to": "Patient Appointment"}]},
				"Doctor Clinic": {"items": [{"link_type": "DocType", "link_to": "Patient Appointment"}]},
			},
			canonical_shell={"DocType": {"Patient Appointment": "Reception"}, "Report": {}},
		)
		use_job_shell(bootinfo, JOB_SHELLS["طبيب"])
		self.assertEqual(bootinfo.canonical_shell["DocType"]["Patient Appointment"], "Doctor Clinic")

	def test_setup_keeps_existing_rules_and_runs_twice(self):
		from shifa.setup.staff import setup_staff_permissions

		setup_staff_permissions()
		setup_staff_permissions()
		rules = frappe.get_all("Custom DocPerm", {"parent": "Medication", "role": "Physician", "permlevel": 0})
		self.assertEqual(len(rules), 1)
		# The roles Marley ships keep their own access.
		self.assertTrue(frappe.db.exists("Custom DocPerm", {"parent": "Medication", "role": "Healthcare Administrator"}))

	def test_doctor_orders_ward_medication(self):
		from shifa.setup.staff import setup_staff_permissions

		setup_staff_permissions()
		rule = frappe.db.get_value(
			"Custom DocPerm",
			{"parent": "Inpatient Medication Order", "role": "Physician", "permlevel": 0},
			["create", "submit"],
			as_dict=True,
		)
		self.assertEqual((rule.create, rule.submit), (1, 1))


class TestPlaceholderEmails(IntegrationTestCase):
	def test_placeholder_domains_are_not_reserved(self):
		# Frappe refuses ".invalid" for new users outside tests, so tests cannot catch it by saving.
		from shifa.portal import PATIENT_EMAIL_DOMAIN
		from shifa.setup.staff import STAFF_EMAIL_DOMAIN

		for domain in (STAFF_EMAIL_DOMAIN, PATIENT_EMAIL_DOMAIN):
			self.assertFalse(domain.endswith(".invalid"), domain)
		frappe.set_user("Administrator")
		result = create_staff_user("حسن علي", unique_username(), "كاشير")
		self.assertTrue(result["user"].endswith("@" + STAFF_EMAIL_DOMAIN))
