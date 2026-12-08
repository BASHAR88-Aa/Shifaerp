import frappe
from frappe.tests import IntegrationTestCase

from shifa.setup.laboratory import LAB_PRINT_FORMAT, setup_laboratory


class TestLabPrint(IntegrationTestCase):
	def test_lab_result_is_default_print(self):
		setup_laboratory()
		frappe.clear_cache(doctype="Lab Test")
		self.assertEqual(frappe.get_meta("Lab Test").default_print_format, LAB_PRINT_FORMAT)

	def test_print_format_renders(self):
		html = frappe.render_template(
			frappe.db.get_value("Print Format", LAB_PRINT_FORMAT, "html"),
			{
				"doc": frappe._dict(
					docstatus=1,
					patient="P-1",
					patient_name="محمد",
					patient_age="41",
					normal_test_items=[
						frappe._dict(lab_test_event="Hemoglobin", result_value="14.2", lab_test_uom="g/dL", normal_range="13.5 - 17.5")
					],
				),
				"letter_head": None,
				"no_letterhead": 1,
			},
		)
		self.assertIn("Hemoglobin", html)
		self.assertIn("14.2 g/dL", html)
		self.assertNotIn('class="flag"', html)
		self.assertNotIn("class=\"draft\"", html)

	def test_high_and_low_marked(self):
		html = frappe.render_template(
			frappe.db.get_value("Print Format", LAB_PRINT_FORMAT, "html"),
			{
				"doc": frappe._dict(
					docstatus=1,
					patient="P-1",
					patient_name="محمد",
					normal_test_items=[
						frappe._dict(lab_test_name="FBS", result_value="145", normal_range="70 - 110"),
						frappe._dict(lab_test_name="Hb", result_value="11", normal_range="13.5 - 17.5"),
					],
				),
				"letter_head": None,
				"no_letterhead": 1,
			},
		)
		self.assertIn('<span class="flag">H</span>', html)
		self.assertIn('<span class="flag">L</span>', html)


class TestResultFlag(IntegrationTestCase):
	def test_ranges(self):
		from shifa.laboratory.flags import result_flag

		cases = [
			("145", "70 - 110", "H"),
			("60", "70-110 mg/dL", "L"),
			("90", "70 - 110", ""),
			("6", "< 5", "H"),
			("50", "> 60", "L"),
			("١٤٥", "70 - 110", "H"),
			("Positive", "Negative", ""),
			("3", "Male: 13-17", ""),
		]
		for value, normal_range, flag in cases:
			self.assertEqual(result_flag(value, normal_range), flag, (value, normal_range))
