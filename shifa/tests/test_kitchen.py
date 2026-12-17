"""Kitchen and diet: the diet order and its history on the admission, the meal sheet of the admitted
patients by ward and bed (food allergies only, NPO patients get no meal), regeneration following
diet changes, delivery by ward, the production report, the daily job, and billing the delivered
companion meals, with the Odoo suite's test values."""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, now_datetime, nowdate

from shifa.inpatient.ward import create_ward
from shifa.setup.inpatient import UNIT_TYPES, setup_inpatient
from shifa.setup.support import DIET_TYPES, NPO_DIET, REGULAR_DIET, SUPPORT_ITEMS, setup_support_services
from shifa.shifa.report.kitchen_production.kitchen_production import execute as kitchen_production
from shifa.support.kitchen import generate_todays_meal_sheets, unbilled_companion_meals
from shifa.tests.test_accounts import company
from shifa.tests.test_dental import bill

DIABETIC, SOFT = DIET_TYPES[1][0], DIET_TYPES[4][0]


def allergy(name, category):
	if not frappe.db.exists("Allergy", name):
		frappe.get_doc({"doctype": "Allergy", "allergy_name": name, "category": category}).insert(ignore_permissions=True)
	return name


class TestKitchen(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_inpatient()
		setup_support_services()
		# free every admission so the sheets only hold our patients
		frappe.db.sql("update `tabInpatient Record` set status='Discharged' where status in ('Admitted', 'Discharge Scheduled')")
		cls.ward = create_ward(f"ردهة المطبخ {frappe.generate_hash(length=4)}", UNIT_TYPES[0][0], 3, company())
		cls.adm1 = cls.admit(cls.ward["beds"][0], [(allergy("فستق", "Food"), "Major"), (allergy("غبار الطلع اختبار", "Environment"), "Severe")])
		cls.adm2 = cls.admit(cls.ward["beds"][1])
		cls.adm3 = cls.admit(cls.ward["beds"][2])  # no diet order: the regular diet
		cls.order(cls.adm1, DIABETIC, companion_meals=2)
		cls.order(cls.adm2, NPO_DIET)

	@classmethod
	def admit(cls, bed, allergies=()):
		patient = frappe.get_doc({"doctype": "Patient", "first_name": f"حمية {frappe.generate_hash(length=4)}", "sex": "Male"}).insert(
			ignore_permissions=True
		)
		for name, severity in allergies:
			frappe.get_doc({"doctype": "Patient Allergy", "patient": patient.name, "allergy": name, "severity": severity}).insert(
				ignore_permissions=True
			)
		record = frappe.get_doc(
			{"doctype": "Inpatient Record", "patient": patient.name, "company": company(), "scheduled_date": nowdate(), "expected_length_of_stay": 3}
		).insert(ignore_permissions=True)
		record.admit(bed, add_to_date(now_datetime(), hours=-2))
		record.reload()
		return record

	@classmethod
	def order(cls, record, diet, **values):
		return frappe.get_doc({"doctype": "Diet Order", "inpatient_record": record.name, "diet_type": diet, **values}).insert()

	def sheet(self, meal="Snack", date="2030-01-01"):
		return frappe.get_doc({"doctype": "Meal Sheet", "meal": meal, "meal_date": date, "company": company()}).insert()

	def lines(self, sheet):
		return {l.inpatient_record: l for l in sheet.patients}

	def test_diet_order_history(self):
		self.assertEqual(frappe.db.get_value("Inpatient Record", self.adm1.name, "shifa_diet_type"), DIABETIC)
		first = frappe.get_all("Diet Order", filters={"inpatient_record": self.adm1.name}, pluck="name")[0]
		later = self.order(self.adm1, DIABETIC, instructions="بدون سكر مضاف", companion_meals=2)
		self.assertEqual(frappe.db.get_value("Diet Order", first, "order_status"), "Replaced")
		self.assertEqual(later.order_status, "Active")
		self.assertEqual(frappe.db.get_value("Inpatient Record", self.adm1.name, "shifa_diet_instructions"), "بدون سكر مضاف")
		self.assertEqual(frappe.db.count("Diet Order", {"inpatient_record": self.adm1.name}), 2)

	def test_sheet_generation_delivery_and_billing(self):
		sheet = self.sheet()
		sheet.generate()
		self.assertEqual(len(sheet.patients), 3)
		line1 = self.lines(sheet)[self.adm1.name]
		self.assertEqual(line1.allergies, "فستق", "only food allergies are printed")
		self.assertEqual(line1.bed, self.ward["beds"][0])
		self.assertEqual(line1.ward, self.ward["ward"])
		self.assertEqual(sheet.meal_count, 2)
		self.assertEqual(sheet.npo_count, 1)
		self.assertEqual(sheet.companion_count, 2)
		self.assertIn(DIABETIC, sheet.production_summary)
		# a diet change is picked up when the sheet is loaded again
		self.order(self.adm2, SOFT)
		sheet.generate()
		self.assertEqual(len(sheet.patients), 3)
		self.assertEqual(sheet.npo_count, 0)
		self.order(self.adm2, NPO_DIET)
		sheet.mark_prepared()
		self.assertRaises(frappe.ValidationError, sheet.generate)
		sheet.reload()
		sheet.confirm_delivery(self.ward["ward"])
		self.assertEqual(sheet.status, "Delivered")
		self.assertTrue(all(l.delivered for l in sheet.patients))

		html = frappe.get_print("Meal Sheet", sheet.name, "Shifa Meal Sheet")
		self.assertIn(line1.patient_name, html)
		self.assertIn("فستق", html)

		_columns, rows = kitchen_production({"date": "2030-01-01", "company": company()})
		diabetic = next(r for r in rows if r["diet_type"] == DIABETIC)
		self.assertEqual(diabetic["snack"], 1)

		lines = unbilled_companion_meals(self.adm1.patient, company())
		self.assertEqual([(l["service"], l["qty"]) for l in lines], [(SUPPORT_ITEMS["companion_meal_item"][0], 2)])
		invoice = bill(self.adm1.patient, lines)
		self.assertEqual(invoice.net_total, 2 * 5000)
		self.assertEqual(unbilled_companion_meals(self.adm1.patient, company()), [])
		sheet.reload()
		sheet.patients[0].companion_meals = 5
		self.assertRaises(frappe.ValidationError, sheet.save)

	def test_regular_diet_by_default_and_unique_sheet(self):
		sheet = self.sheet("Breakfast", "2030-01-02")
		self.assertRaises(frappe.ValidationError, self.sheet, "Breakfast", "2030-01-02")
		sheet.generate()
		self.assertEqual(self.lines(sheet)[self.adm3.name].diet_type, REGULAR_DIET)
		# a discharged patient leaves the sheet when it is loaded again
		frappe.db.set_value("Inpatient Record", self.adm3.name, "status", "Discharged")
		sheet.generate()
		self.assertNotIn(self.adm3.name, self.lines(sheet))
		frappe.db.set_value("Inpatient Record", self.adm3.name, "status", "Admitted")

	def test_daily_job_is_idempotent(self):
		generate_todays_meal_sheets()
		count = frappe.db.count("Meal Sheet")
		generate_todays_meal_sheets()
		self.assertEqual(frappe.db.count("Meal Sheet"), count)
		breakfast = frappe.get_doc("Meal Sheet", {"meal": "Breakfast", "meal_date": nowdate(), "company": company()})
		self.assertEqual(len(self.lines(breakfast)), 3)
