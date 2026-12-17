"""WHO growth z-scores and charts, and developmental milestones, with the Odoo suite's test values."""

import frappe
from dateutil.relativedelta import relativedelta
from frappe.tests import IntegrationTestCase
from frappe.utils import getdate, nowdate

from shifa.setup.specialty import MILESTONE_SITS, MILESTONE_WALKS, setup_specialty_clinics
from shifa.specialty.pediatrics import growth_charts, growth_from_encounter, height_in_cm, milestone_checklist, who_zscore
from shifa.tests.test_accounts import make_practitioner
from shifa.tests.test_consent import make_encounter


def make_child(months=12, sex="Female"):
	return frappe.get_doc(
		{
			"doctype": "Patient",
			"first_name": f"طفل {frappe.generate_hash(length=5)}",
			"sex": sex,
			"dob": getdate(nowdate()) - relativedelta(months=months),
		}
	).insert(ignore_permissions=True)


class TestPediatrics(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_specialty_clinics()

	def measure(self, patient, **values):
		return frappe.get_doc(
			{"doctype": "Growth Measurement", "patient": patient.name, "measurement_date": nowdate(), **values}
		).insert()

	def test_who_zscores(self):
		# medians give z = 0, the WHO reference values at +/-2 SD give +/-2
		self.assertAlmostEqual(who_zscore("wfa", "Male", 0, 3.3464), 0, places=2)
		self.assertAlmostEqual(who_zscore("lhfa", "Female", 0, 49.1477), 0, places=2)
		self.assertAlmostEqual(who_zscore("wfa", "Male", 60, 14.1), -2, delta=0.05)
		self.assertAlmostEqual(who_zscore("wfa", "Male", 60, 24.2), 2, delta=0.05)
		self.assertLess(who_zscore("wfa", "Male", 12, 6.0), -3)
		self.assertIsNone(who_zscore("wfa", "Male", 70, 20))
		self.assertIsNone(who_zscore("wfa", "Other", 12, 9))
		self.assertIsNone(who_zscore("hcfa", "Female", 12, 0))

	def test_measurement_assessment_and_chart(self):
		child = make_child()
		normal = self.measure(child, weight=8.9, height=74, head_circumference=44.9)
		self.assertAlmostEqual(normal.age_months, 12, delta=0.3)
		self.assertEqual(normal.is_abnormal, 0)
		self.assertEqual(normal.has_zscores, 1)
		self.assertEqual(normal.assessment, frappe._("Normal growth"))
		self.assertAlmostEqual(normal.bmi, 16.3, delta=0.05)
		underweight = self.measure(child, weight=6.5, height=68)
		self.assertEqual(underweight.is_abnormal, 1)
		self.assertIn(frappe._("Underweight"), underweight.assessment)
		self.assertIn(frappe._("Stunted"), underweight.assessment)
		charts = growth_charts(child.name)
		self.assertEqual(charts["count"], 2)
		self.assertIn("<svg", charts["charts"]["wfa"])
		self.assertIn("<circle", charts["charts"]["lhfa"])
		self.assertEqual(charts["is_abnormal"], 1)
		# the form shows the charts under the measurement
		from frappe.desk.form.load import getdoc

		getdoc("Growth Measurement", normal.name)
		self.assertIn("<svg", frappe.response.docs[-1].get("__onload")["growth_charts"]["hcfa"])
		adult = frappe.get_doc(
			{"doctype": "Patient", "first_name": f"بالغ {frappe.generate_hash(length=4)}", "sex": "Male", "dob": "1990-01-01"}
		).insert(ignore_permissions=True)
		adult_measure = self.measure(adult, weight=80, height=180)
		self.assertEqual(adult_measure.has_zscores, 0)
		self.assertEqual(adult_measure.assessment, "")
		self.assertRaises(frappe.ValidationError, self.measure, child, weight=300)

	def test_milestones(self):
		child = make_child(12)
		checklist = frappe.get_doc("Milestone Checklist", milestone_checklist(child.name))
		self.assertEqual(len(checklist.milestones), frappe.db.count("Developmental Milestone", {"disabled": 0}))
		sits = next(r for r in checklist.milestones if r.milestone == MILESTONE_SITS)
		walks = next(r for r in checklist.milestones if r.milestone == MILESTONE_WALKS)
		self.assertEqual(sits.status, "Delayed - Refer")
		self.assertEqual(walks.status, "Due")
		self.assertGreater(checklist.delayed_count, 0)
		sits.achieved, sits.achieved_age_months = 1, 8
		checklist.save()
		self.assertEqual(next(r for r in checklist.milestones if r.milestone == MILESTONE_SITS).status, "Achieved")
		sits = next(r for r in checklist.milestones if r.milestone == MILESTONE_SITS)
		sits.achieved_age_months = 11
		checklist.save()
		self.assertEqual(sits.status, "Achieved Late")
		# opening it again adds nothing and keeps the one checklist
		self.assertEqual(milestone_checklist(child.name), checklist.name)
		self.assertEqual(len(frappe.get_doc("Milestone Checklist", checklist.name).milestones), len(checklist.milestones))

	def test_vital_signs_become_a_growth_measurement(self):
		self.assertEqual(height_in_cm(0.75), 75)
		self.assertEqual(height_in_cm(75), 75)
		child = make_child(12)
		encounter = make_encounter(child, make_practitioner())
		vitals = frappe.get_doc(
			{
				"doctype": "Vital Signs",
				"patient": child.name,
				"encounter": encounter.name,
				"signs_date": nowdate(),
				"weight": 9,
				"height": 0.75,
				"shifa_head_circumference": 45,
			}
		).insert(ignore_permissions=True)
		vitals.submit()
		growth = frappe.get_all(
			"Growth Measurement", filters={"patient": child.name}, fields=["name", "height", "head_circumference", "vital_signs"]
		)
		self.assertEqual(len(growth), 1)
		self.assertEqual(growth[0].height, 75)
		self.assertEqual(growth[0].head_circumference, 45)
		self.assertEqual(growth_from_encounter(encounter.name), {"name": growth[0].name})
		# another visit the same day finds that day's measurement; a child without vital signs gets a new one
		self.assertEqual(growth_from_encounter(make_encounter(child, make_practitioner()).name), {"name": growth[0].name})
		other = make_child(6)
		self.assertEqual(growth_from_encounter(make_encounter(other, make_practitioner()).name)["new"]["patient"], other.name)
