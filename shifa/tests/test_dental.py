"""Dental chart, treatment plan and estimate, procedures done on a visit and billing, with the Odoo
suite's test values (composite filling 35,000 IQD less 10% = 31,500)."""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt, nowdate

from shifa.accounts.payments import ensure_customer
from shifa.setup.specialty import DENTAL_COMPOSITE, DENTAL_PROCEDURES, setup_specialty_clinics
from shifa.specialty.dental import (
	TEETH,
	chart_meta,
	chart_state,
	open_chart,
	open_plan,
	record_condition,
	tooth_name,
	unbilled_dental_procedures,
)
from shifa.surgery.charges import get_healthcare_services_to_invoice
from shifa.tests.test_accounts import company, make_patient, make_practitioner
from shifa.tests.test_consent import make_encounter, render


def bill(patient, lines):
	"""Submit a sales invoice for the "Get Items From" rows, as the cashier would."""
	invoice = frappe.get_doc(
		{
			"doctype": "Sales Invoice",
			"company": company(),
			"customer": ensure_customer(patient),
			"patient": patient,
			"posting_date": nowdate(),
			"due_date": nowdate(),
			"items": [
				{
					"item_code": line["service"],
					"qty": line.get("qty") or 1,
					"rate": flt(line.get("rate")),
					"reference_dt": line["reference_type"],
					"reference_dn": line["reference_name"],
				}
				for line in lines
			],
		}
	).insert(ignore_permissions=True)
	invoice.submit()
	return invoice


class TestDental(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_specialty_clinics()
		cls.practitioner = make_practitioner()

	def test_teeth_and_catalogue(self):
		self.assertEqual(len(TEETH), 52)
		self.assertEqual(len(TEETH) - 32, 20)
		self.assertIn("(", tooth_name("85"))
		self.assertEqual(frappe.db.count("Dental Procedure"), len(DENTAL_PROCEDURES))
		composite = frappe.get_doc("Dental Procedure", DENTAL_COMPOSITE)
		self.assertEqual(composite.result_condition, "Filling")
		self.assertEqual(
			frappe.db.get_value("Item Price", {"item_code": composite.item, "selling": 1}, "price_list_rate"), 35000
		)

	def test_chart_and_surfaces(self):
		patient = make_patient()
		self.assertEqual(open_chart(patient.name), patient.name)
		chart = record_condition(patient.name, 36, "Caries", "om")
		self.assertEqual(chart_state(chart)["36"].condition, "Caries")
		self.assertEqual(chart_state(chart)["36"].surfaces, "MO")
		self.assertEqual(chart.dentition, "Permanent Teeth")
		self.assertEqual(chart_meta(patient.name)["colors"]["Caries"], "#e74c3c")
		self.assertRaises(frappe.ValidationError, record_condition, patient.name, 36, "Caries", "XZ")
		# a primary tooth shows the primary rows too
		chart = record_condition(patient.name, 85, "Caries")
		self.assertEqual(chart.dentition, "Mixed Dentition")

	def test_plan_done_and_billed(self):
		patient = make_patient()
		encounter = make_encounter(patient, self.practitioner)
		self.assertEqual(open_plan(patient.name, encounter.name)["new"]["encounter"], encounter.name)
		plan = frappe.get_doc(
			{
				"doctype": "Dental Treatment Plan",
				"patient": patient.name,
				"items": [{"tooth": "36", "surfaces": "o", "procedure": DENTAL_COMPOSITE, "discount_percentage": 10}],
			}
		).insert()
		row = plan.items[0]
		self.assertEqual((row.rate, row.amount, row.result_condition), (35000, 31500, "Filling"))
		self.assertEqual((plan.total_estimate, plan.total_remaining, plan.status), (31500, 31500, "Proposed"))
		self.assertIn("36", chart_meta(patient.name)["planned"])
		self.assertEqual(open_plan(patient.name)["name"], plan.name)
		print_html = render(plan)
		self.assertIn('dir="rtl"', print_html)
		self.assertIn(DENTAL_COMPOSITE, print_html)

		plan.mark_done([row.name], encounter.name)
		plan.reload()
		row = plan.items[0]
		self.assertEqual((row.status, row.encounter, row.practitioner), ("Done", encounter.name, self.practitioner.name))
		self.assertEqual((plan.status, plan.total_done, plan.total_remaining), ("Finished", 31500, 0))
		self.assertEqual(chart_state(frappe.get_doc("Dental Chart", patient.name))["36"].condition, "Filling")

		lines = unbilled_dental_procedures(patient.name, company())
		self.assertEqual([(l["reference_name"], l["rate"]) for l in lines], [(row.name, 31500)])
		services = get_healthcare_services_to_invoice(patient.name, ensure_customer(patient.name), company())
		self.assertIn(row.name, [r.get("reference_name") for r in services])
		invoice = bill(patient.name, lines)
		self.assertEqual(invoice.net_total, 31500)
		self.assertEqual(frappe.db.get_value("Dental Treatment Plan Item", row.name, "invoiced"), 1)
		self.assertEqual(unbilled_dental_procedures(patient.name, company()), [])
		plan.reload()
		self.assertRaises(frappe.ValidationError, plan.cancel_procedures, [row.name])
		plan.reload()
		plan.items[0].rate = 1000
		self.assertRaises(frappe.ValidationError, plan.save)
		invoice.cancel()
		self.assertEqual(frappe.db.get_value("Dental Treatment Plan Item", row.name, "invoiced"), 0)
