"""Eye examination from the visit, the high IOP alert (above 21 mmHg), the value checks and the
glasses prescription, with the Odoo suite's test values."""

import frappe
from frappe.tests import IntegrationTestCase

from shifa.setup.specialty import setup_specialty_clinics
from shifa.specialty.ophthalmology import fmt_power, history, is_high_iop, open_exam
from shifa.tests.test_accounts import make_patient, make_practitioner
from shifa.tests.test_consent import make_encounter, render


class TestOphthalmology(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_specialty_clinics()
		cls.practitioner = make_practitioner()

	def test_exam_from_visit_and_iop_alert(self):
		patient = make_patient()
		encounter = make_encounter(patient, self.practitioner)
		values = open_exam(encounter.name)["new"]
		self.assertEqual((values["patient"], values["practitioner"]), (patient.name, self.practitioner.name))
		exam = frappe.get_doc(dict(values, doctype="Eye Examination")).insert()
		self.assertEqual(open_exam(encounter.name)["name"], exam.name)
		self.assertFalse(exam.high_iop)
		self.assertTrue(is_high_iop(22, 0))
		self.assertFalse(is_high_iop(21, 21))
		exam.update({"iop_od": 28, "sph_od": -2.0, "cyl_od": -0.75, "axis_od": 90, "glasses_prescribed": 1, "va_best_od": "6/6"})
		exam.save()
		self.assertTrue(exam.high_iop)
		comments = frappe.get_all(
			"Comment", filters={"reference_doctype": "Eye Examination", "reference_name": exam.name}, pluck="content"
		)
		self.assertTrue(any("28" in (c or "") for c in comments))
		# the alert is left once, not on every save
		exam.save()
		self.assertEqual(
			frappe.db.count("Comment", {"reference_doctype": "Eye Examination", "reference_name": exam.name, "comment_type": "Comment"}), 1
		)
		self.assertEqual(fmt_power(-2.0), "-2.00")
		self.assertEqual(fmt_power(0), "Plano")
		self.assertEqual(fmt_power(1.25), "+1.25")
		html = render(exam)
		self.assertIn('dir="rtl"', html)
		self.assertIn("-2.00", html)
		self.assertIn("-0.75", html)
		self.assertIn("90°", html)
		self.assertIn("Plano", html)
		# the history of the next examination shows this one
		later = frappe.get_doc({"doctype": "Eye Examination", "patient": patient.name}).insert()
		rows = history(patient.name, exclude=later.name)
		self.assertEqual([r.name for r in rows], [exam.name])
		self.assertEqual(rows[0].rx_od, "-2.00 / -0.75 × 90°")

	def test_constraints(self):
		patient = make_patient()
		for values in ({"axis_od": 200}, {"cup_disc_os": 1.5}, {"iop_os": 90}):
			self.assertRaises(
				frappe.ValidationError,
				frappe.get_doc({"doctype": "Eye Examination", "patient": patient.name, **values}).insert,
			)
