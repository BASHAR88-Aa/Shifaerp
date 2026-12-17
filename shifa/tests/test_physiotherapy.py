"""Physiotherapy on Marley's therapy plan and session: pain scores, modalities, missed and remaining
sessions, progress, and the prepaid package billed from the plan (the Odoo suite's 6 sessions and
70,000 IQD package)."""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import nowdate

from shifa.setup.specialty import PHYSIO_MODALITIES, PHYSIO_SESSION, setup_specialty_clinics
from shifa.specialty.physiotherapy import record_missed_session, unbilled_therapy_packages
from shifa.tests.test_accounts import company, make_patient, make_practitioner
from shifa.tests.test_dental import bill

THERAPY = PHYSIO_SESSION[0]


class TestPhysiotherapy(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_specialty_clinics()
		cls.practitioner = make_practitioner()

	def plan(self, patient, **values):
		return frappe.get_doc(
			{
				"doctype": "Therapy Plan",
				"patient": patient.name,
				"practitioner": self.practitioner.name,
				"company": company(),
				"start_date": nowdate(),
				"therapy_plan_details": [{"therapy_type": THERAPY, "no_of_sessions": 6}],
				**values,
			}
		).insert()

	def session(self, plan, hour, **values):
		return frappe.get_doc(
			{
				"doctype": "Therapy Session",
				"therapy_plan": plan.name,
				"patient": plan.patient,
				"therapy_type": THERAPY,
				"practitioner": self.practitioner.name,
				"company": company(),
				"start_date": nowdate(),
				"start_time": f"{hour:02d}:00:00",
				"duration": 45,
				**values,
			}
		).insert()

	def test_seeds(self):
		self.assertEqual(frappe.db.count("Physiotherapy Modality"), len(PHYSIO_MODALITIES))
		therapy = frappe.get_doc("Therapy Type", THERAPY)
		self.assertTrue(therapy.is_billable)
		self.assertEqual(therapy.rate, 15000)

	def test_sessions_pain_and_missed(self):
		patient = make_patient()
		plan = self.plan(patient)
		self.assertEqual((plan.shifa_remaining_sessions, plan.shifa_missed_sessions, plan.shifa_progress), (6, 0, 0))
		first = self.session(
			plan, 8, shifa_pain_before=7, shifa_pain_after=5, shifa_modalities=[{"modality": PHYSIO_MODALITIES[2]}],
			shifa_range_of_motion="Knee flexion 0-90",
		)
		first.submit()
		second = self.session(plan, 10, shifa_pain_before=5, shifa_pain_after=3)
		second.submit()
		self.assertEqual(record_missed_session(plan.name, nowdate(), THERAPY, "سفر"), 1)
		plan.reload()
		self.assertEqual(plan.total_sessions_completed, 2)
		self.assertEqual(plan.shifa_missed_sessions, 1)
		self.assertEqual(plan.shifa_remaining_sessions, 4)
		self.assertAlmostEqual(plan.shifa_progress, 33.3, places=1)
		self.assertEqual((plan.shifa_first_pain, plan.shifa_last_pain), (7, 3))
		self.assertEqual([m.modality for m in frappe.get_doc("Therapy Session", first.name).shifa_modalities], [PHYSIO_MODALITIES[2]])
		self.assertRaises(frappe.ValidationError, self.session, plan, 12, shifa_pain_before=12)

	def test_package_billed_from_the_plan(self):
		code = f"باقة علاج طبيعي {frappe.generate_hash(length=4)}"
		template = frappe.get_doc(
			{
				"doctype": "Therapy Plan Template",
				"plan_name": code,
				"item_code": code,
				"item_name": code,
				"item_group": "Services",
				"therapy_types": [{"therapy_type": THERAPY, "no_of_sessions": 6, "rate": 70000 / 6, "amount": 70000}],
			}
		).insert(ignore_permissions=True)
		template.reload()
		self.assertTrue(template.linked_item)
		patient = make_patient()
		plan = self.plan(patient, therapy_plan_template=template.name)
		lines = unbilled_therapy_packages(patient.name, company())
		self.assertEqual([(l["reference_name"], l["rate"]) for l in lines], [(plan.name, 70000)])
		invoice = bill(patient.name, lines)
		self.assertEqual(invoice.net_total, 70000)
		self.assertEqual(frappe.db.get_value("Therapy Plan", plan.name, "invoiced"), 1)
		self.assertEqual(unbilled_therapy_packages(patient.name, company()), [])
		# a plain plan is billed per session by Marley, not as a package
		self.plan(make_patient())
		self.assertEqual(unbilled_therapy_packages(patient.name, company()), [])
