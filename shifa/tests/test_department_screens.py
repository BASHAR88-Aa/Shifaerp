import frappe
from frappe.tests import IntegrationTestCase

from shifa.home import DEPARTMENTS, get_home
from shifa.setup.forms import FOLDED_SECTIONS, setup_form_layout, setup_patient_links
from shifa.setup.install import use_arabic

HOME_SIDEBAR = {
	"Patient": "Reception",
	"Patient Appointment": "Reception",
	"Patient Encounter": "Doctor Clinic",
	"Lab Test": "Laboratory",
	"Sample Collection": "Laboratory",
	"Medication Request": "Pharmacy",
	"Emergency Record": "Emergency Room",
	"Inpatient Record": "Wards",
	"Nursing Task": "Wards",
}

KANBAN_BOARDS = ["Appointments Board", "Lab Tests Board", "Emergency Board", "Admissions Board"]


class TestDepartmentScreens(IntegrationTestCase):
	def test_each_department_has_a_workspace_and_sidebar(self):
		for name, *_ in DEPARTMENTS:
			self.assertTrue(frappe.db.exists("Workspace", name), name)
			self.assertTrue(frappe.db.exists("Sidebar", name), name)

	def test_department_workspaces_live_in_their_own_module(self):
		# The desk picks a workspace's sidebar by module, so two departments must never share one.
		modules = [frappe.db.get_value("Workspace", name, "module") for name, *_ in DEPARTMENTS]
		self.assertEqual(len(modules), len(set(modules)))

	def test_hospital_records_open_in_their_department(self):
		# A record opened from a link, a scan or a reload lands in the department's sidebar, not in
		# the Healthcare app's own (Lab Test used to open under "Diagnostics").
		for doctype, sidebar in HOME_SIDEBAR.items():
			claims = frappe.get_all(
				"Sidebar Item",
				filters={"link_type": "DocType", "link_to": doctype, "is_default_module": 1},
				pluck="parent",
			)
			self.assertEqual(claims, [sidebar], doctype)

	def test_rare_sections_are_folded(self):
		setup_form_layout()
		for doctype, sections in FOLDED_SECTIONS.items():
			meta = frappe.get_meta(doctype)
			for fieldname in sections:
				self.assertTrue(meta.get_field(fieldname).collapsible, f"{doctype}.{fieldname}")

	def test_encounter_lab_grid_shows_the_lab_test(self):
		setup_form_layout()
		frappe.clear_cache(doctype="Lab Prescription")
		meta = frappe.get_meta("Lab Prescription")
		self.assertTrue(meta.get_field("lab_test_code").in_list_view)
		# imaging has its own table now (shifa_imaging_prescription)
		self.assertEqual(meta.get_field("observation_template").label, "Other Test")
		self.assertEqual(frappe.get_meta("Inpatient Record").get_field("inpatient_occupancies").label, "Bed History")

	def test_insurance_fields_hidden_without_insurers(self):
		if frappe.db.count("Insurance Payor"):
			return
		setup_form_layout()
		for doctype, fields in (("Patient Encounter", ["insurance_section"]), ("Sales Invoice", ["total_insurance_coverage_amount"])):
			frappe.clear_cache(doctype=doctype)
			for field in fields:
				self.assertTrue(frappe.get_meta(doctype).get_field(field).hidden, f"{doctype}.{field}")

	def test_patients_show_by_current_name(self):
		setup_patient_links()
		meta = frappe.get_meta("Patient")
		self.assertTrue(meta.show_title_field_in_link)
		self.assertIn("shifa_file_number", meta.search_fields)
		self.assertEqual(frappe.db.get_single_value("Healthcare Settings", "patient_name_by"), "Naming Series")

	def test_wizard_in_english_still_gives_arabic(self):
		frappe.db.set_single_value("System Settings", "language", "en")
		frappe.db.set_value("User", "Administrator", "language", "en")
		use_arabic()
		self.assertEqual(frappe.db.get_single_value("System Settings", "language"), "ar")
		self.assertEqual(frappe.db.get_value("User", "Administrator", "language"), "ar")

	def test_kanban_boards_are_standard(self):
		for name in KANBAN_BOARDS:
			self.assertEqual(frappe.db.get_value("Kanban Board", name, "is_standard"), "Yes", name)

	def test_home_lists_departments_for_administrator(self):
		frappe.set_user("Administrator")
		home = get_home()
		labels = [d["label"] for d in home["departments"]]
		self.assertIn("Reception", labels)
		self.assertIn("Hospital Management", labels)
		self.assertTrue(all(d["route"].startswith("/desk/") for d in home["departments"]))

	def test_home_hides_departments_without_permission(self):
		user = "shifa-no-roles@example.com"
		if not frappe.db.exists("User", user):
			frappe.get_doc({"doctype": "User", "email": user, "first_name": "No Roles", "send_welcome_email": 0}).insert(
				ignore_permissions=True
			)
		frappe.set_user(user)
		try:
			self.assertEqual(get_home()["departments"], [])
		finally:
			frappe.set_user("Administrator")

	def test_appointments_board_has_no_hidden_filters(self):
		# A board's own filters apply on the server but never show in its filter bar.
		self.assertEqual(frappe.db.get_value("Kanban Board", "Appointments Board", "filters"), "[]")

	def test_today_shortcuts_open_todays_list(self):
		for workspace, label in (("Doctor Clinic", "My Patients Today"), ("Reception", "Today's Appointments")):
			view, stats_filter = frappe.db.get_value(
				"Workspace Shortcut", {"parent": workspace, "label": label}, ["doc_view", "stats_filter"]
			)
			self.assertEqual(view, "List")
			self.assertIn("appointment_date", stats_filter or "")
