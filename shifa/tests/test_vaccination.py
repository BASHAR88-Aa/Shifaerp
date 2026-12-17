"""Vaccination plans from the Iraqi EPI schedule, giving a dose, the overdue job and billing, with the
Odoo suite's test values."""

import frappe
from dateutil.relativedelta import relativedelta
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt, getdate, nowdate

from shifa.accounts.payments import ensure_customer
from shifa.setup.specialty import (
	PAID_VACCINES,
	SCHEDULE,
	SCHEDULE_DOSES,
	SINGLE,
	VACCINATION_CARD_PRINT_FORMAT,
	VACCINES,
	setup_specialty_clinics,
)
from shifa.specialty.vaccination import (
	generate_plan,
	mark_overdue,
	mark_past_doses_given,
	unbilled_vaccinations,
)
from shifa.surgery.charges import get_healthcare_services_to_invoice
from shifa.tests.test_pediatrics import make_child

BCG, MMR, FLU = VACCINES["bcg"][0], VACCINES["mmr"][0], VACCINES["flu"][0]


def company():
	return frappe.db.get_value("Company", {}, "name")


class TestVaccination(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_specialty_clinics()
		frappe.db.set_value("Immunization Schedule", SCHEDULE, "is_default", 1)

	def plan(self, patient):
		return [frappe.get_doc("Vaccination", name) for name in generate_plan(patient.name)]

	def test_the_iraqi_schedule(self):
		schedule = frappe.get_doc("Immunization Schedule", SCHEDULE)
		self.assertEqual(len(schedule.doses), len(SCHEDULE_DOSES))
		self.assertIn("وزارة الصحة", schedule.note)
		self.assertEqual(schedule.doses[-1].age_days, 4 * 365)

	def test_generate_plan_and_past_doses(self):
		baby = make_child(3, "Male")
		plan = self.plan(baby)
		self.assertEqual(len(plan), len(SCHEDULE_DOSES))
		bcg = next(v for v in plan if v.vaccine == BCG)
		self.assertEqual(getdate(bcg.due_date), getdate(baby.dob))
		self.assertEqual(bcg.status, "Overdue")
		self.assertEqual(bcg.dose_label, SINGLE)
		mmr = [v for v in plan if v.vaccine == MMR]
		self.assertEqual(
			sorted(getdate(v.due_date) for v in mmr),
			[getdate(baby.dob) + relativedelta(months=12), getdate(baby.dob) + relativedelta(months=18)],
		)
		self.assertTrue(all(v.status == "Scheduled" for v in mmr))
		# at 3 months: the 3 birth doses and the 4 doses of 2 months
		self.assertEqual(mark_past_doses_given(baby.name), 7)
		bcg.reload()
		self.assertEqual((bcg.status, bcg.given_elsewhere), ("Given", 1))
		self.assertEqual(getdate(bcg.given_date), getdate(bcg.due_date))
		self.assertTrue(all(frappe.db.get_value("Vaccination", v.name, "status") == "Scheduled" for v in mmr))
		# idempotent
		self.assertEqual(generate_plan(baby.name), [])
		no_dob = frappe.get_doc({"doctype": "Patient", "first_name": f"بلا ميلاد {frappe.generate_hash(length=4)}", "sex": "Male"})
		no_dob.insert(ignore_permissions=True)
		self.assertRaises(frappe.ValidationError, generate_plan, no_dob.name)

	def test_give_a_dose_and_bill_it(self):
		baby = make_child(3, "Male")
		dose = frappe.get_doc({"doctype": "Vaccination", "patient": baby.name, "vaccine": FLU, "due_date": nowdate()}).insert()
		self.assertEqual((dose.route, dose.site), ("Intramuscular", "Left Arm"))
		self.assertRaises(frappe.ValidationError, dose.give)
		dose.reload()
		self.assertRaises(frappe.ValidationError, dose.give, batch_no="LOT-1", expiry_date=add_days(nowdate(), -1))
		dose.reload()
		dose.give(batch_no="LOT-1", expiry_date=add_days(nowdate(), 180))
		self.assertEqual(dose.status, "Given")
		self.assertEqual(getdate(dose.given_date), getdate(nowdate()))
		self.assertEqual(dose.given_by, frappe.session.user)

		item = PAID_VACCINES["flu"][0]
		lines = unbilled_vaccinations(baby.name, company())
		self.assertEqual([(l["service"], l["reference_type"], l["reference_name"]) for l in lines], [(item, "Vaccination", dose.name)])
		self.assertIn(dose.name, [r.get("reference_name") for r in get_healthcare_services_to_invoice(baby.name, ensure_customer(baby.name), company())])
		invoice = frappe.get_doc(
			{
				"doctype": "Sales Invoice",
				"company": company(),
				"customer": ensure_customer(baby.name),
				"patient": baby.name,
				"posting_date": nowdate(),
				"due_date": nowdate(),
				"items": [
					{"item_code": item, "qty": 1, "rate": flt(lines[0]["rate"]) or 25000, "reference_dt": "Vaccination", "reference_dn": dose.name}
				],
			}
		).insert(ignore_permissions=True)
		invoice.submit()
		self.assertEqual(frappe.db.get_value("Vaccination", dose.name, "invoiced"), 1)
		self.assertEqual(unbilled_vaccinations(baby.name, company()), [])
		dose.reload()
		self.assertRaises(frappe.ValidationError, dose.reset)
		invoice.cancel()
		self.assertEqual(frappe.db.get_value("Vaccination", dose.name, "invoiced"), 0)
		# a free vaccine or a dose given elsewhere is not billed
		bcg = frappe.get_doc({"doctype": "Vaccination", "patient": baby.name, "vaccine": BCG}).insert()
		bcg.give(given_elsewhere=1)
		self.assertEqual([l["reference_name"] for l in unbilled_vaccinations(baby.name, company())], [dose.name])

	def test_overdue_job(self):
		baby = make_child(3, "Male")
		late = frappe.get_doc({"doctype": "Vaccination", "patient": baby.name, "vaccine": BCG, "due_date": add_days(nowdate(), -2)}).insert()
		soon = frappe.get_doc({"doctype": "Vaccination", "patient": baby.name, "vaccine": BCG, "due_date": add_days(nowdate(), 2)}).insert()
		self.assertEqual(late.status, "Overdue")
		frappe.db.set_value("Vaccination", late.name, "status", "Scheduled")
		mark_overdue()
		self.assertEqual(frappe.db.get_value("Vaccination", late.name, "status"), "Overdue")
		self.assertEqual(frappe.db.get_value("Vaccination", soon.name, "status"), "Scheduled")

	def test_vaccination_card(self):
		baby = make_child(3, "Male")
		plan = self.plan(baby)
		html = frappe.render_template(
			frappe.db.get_value("Print Format", VACCINATION_CARD_PRINT_FORMAT, "html"),
			{"doc": frappe.get_doc("Patient", baby.name), "letter_head": None, "no_letterhead": 1},
		)
		self.assertIn('dir="rtl"', html)
		self.assertIn(BCG, html)
		self.assertEqual(html.count("<tr>") - 4, len(plan))
