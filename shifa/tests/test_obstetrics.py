"""Pregnancy file, antenatal visits and deliveries, with the Odoo suite's test values."""

import random

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_years, get_datetime, getdate, now_datetime, nowdate

from shifa.setup.specialty import ANTENATAL_PRINT_FORMAT, RISK_FACTORS, setup_specialty_clinics
from shifa.specialty.obstetrics import gestation, gestational_age, naegele, post_term_alerts, visit_alerts
from shifa.setup.staff import create_staff_user, setup_staff_profiles
from shifa.tests.test_accounts import make_practitioner
from shifa.tests.test_consent import make_encounter, render
from shifa.tests.test_staff import unique_username


def make_mother(years=28, blood_group="O Negative"):
	return frappe.get_doc(
		{
			"doctype": "Patient",
			"first_name": f"أم {frappe.generate_hash(length=5)}",
			"sex": "Female",
			"blood_group": blood_group,
			"dob": add_years(nowdate(), -years),
			"mobile": f"0770{random.randint(1000000, 9999999)}",
		}
	).insert(ignore_permissions=True)


class TestObstetrics(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_specialty_clinics()
		cls.practitioner = make_practitioner()
		setup_staff_profiles()
		cls.nurse = create_staff_user("ممرضة توليد", unique_username(), "ممرض")["user"]

	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")

	def pregnancy(self, mother, days=100, **values):
		return frappe.get_doc(
			{"doctype": "Pregnancy", "patient": mother.name, "lmp": add_days(nowdate(), -days), **values}
		).insert()

	def test_naegele_and_gestational_age(self):
		self.assertEqual(str(naegele("2026-01-01")), "2026-10-08")
		self.assertEqual(gestation("2026-01-01", "2026-05-31"), (21, 3))
		self.assertEqual(gestational_age("2026-01-01", "2025-12-01"), "0+0")
		self.assertEqual(gestational_age(None, "2026-01-01"), "")

	def test_dates_risk_and_visit_alerts(self):
		mother = make_mother()
		pregnancy = self.pregnancy(mother, days=150)
		self.assertTrue(pregnancy.name.startswith("ANC-"))
		self.assertEqual(getdate(pregnancy.edd), getdate(add_days(pregnancy.lmp, 280)))
		self.assertEqual(pregnancy.gestational_age, "21+3")
		self.assertEqual(pregnancy.trimester, frappe._("Second Trimester"))
		self.assertEqual(pregnancy.rh_negative, 1)
		self.assertEqual(frappe.get_doc("Pregnancy", pregnancy.name).as_dict()["gestational_age"], "21+3")
		self.assertEqual(pregnancy.risk_level, "Low Risk")
		# one ongoing pregnancy per mother
		self.assertRaises(frappe.ValidationError, self.pregnancy, mother, 50)
		# before 20 weeks proteinuria does not make it pre-eclampsia
		pregnancy.append(
			"visits",
			{"visit_date": add_days(pregnancy.lmp, 70), "systolic_bp": 150, "diastolic_bp": 100, "urine_protein": "++"},
		)
		pregnancy.save()
		self.assertEqual(pregnancy.visits[0].gestational_age, "10+0")
		self.assertEqual(pregnancy.visits[0].alert, frappe._("Hypertension"))
		pregnancy.append(
			"visits",
			{"visit_date": nowdate(), "systolic_bp": 150, "diastolic_bp": 100, "urine_protein": "++", "fetal_heart_rate": 95},
		)
		pregnancy.save()
		alert = pregnancy.visits[-1].alert
		self.assertIn(frappe._("Suspected pre-eclampsia"), alert)
		self.assertIn(frappe._("Abnormal fetal heart rate"), alert)
		self.assertEqual(pregnancy.risk_level, "High Risk")
		self.assertTrue(
			frappe.db.exists("Comment", {"reference_doctype": "Pregnancy", "reference_name": pregnancy.name, "comment_type": "Info"})
		)
		pregnancy.lmp = add_days(nowdate(), 3)
		self.assertRaises(frappe.ValidationError, pregnancy.save)

	def test_visit_alert_rules(self):
		row = frappe._dict(systolic_bp=120, diastolic_bp=80, ga_weeks=30, haemoglobin=9.5, oedema="Severe")
		self.assertEqual(visit_alerts(row), ", ".join([frappe._("Anaemia"), frappe._("Severe oedema")]))
		self.assertEqual(visit_alerts(frappe._dict(systolic_bp=120, diastolic_bp=80, fetal_heart_rate=140)), "")

	def test_risk_from_age_twins_and_factors(self):
		self.assertEqual(self.pregnancy(make_mother(years=38)).risk_level, "High Risk")
		self.assertEqual(self.pregnancy(make_mother(), multiple_pregnancy="Twins").risk_level, "High Risk")
		self.assertEqual(self.pregnancy(make_mother(), previous_caesareans=2).risk_level, "High Risk")
		factor = self.pregnancy(make_mother(), risk_factors=[{"risk_factor": RISK_FACTORS[0]}])
		self.assertEqual(factor.risk_level, "High Risk")

	def test_delivery_registers_the_newborn(self):
		mother = make_mother()
		pregnancy = self.pregnancy(mother, days=275)
		delivery = frappe.get_doc(
			{
				"doctype": "Delivery Record",
				"pregnancy": pregnancy.name,
				"mode": "Emergency Caesarean",
				"blood_loss_ml": 1200,
				"delivery_datetime": now_datetime(),
			}
		).insert()
		self.assertEqual(delivery.pph, 1)
		self.assertEqual(delivery.gestational_age, "39+2")
		self.assertRaises(frappe.ValidationError, delivery.submit)
		delivery.reload()
		delivery.append("newborns", {"sex": "Male", "birth_weight": 2300, "apgar_1": 6, "apgar_5": 8})
		delivery.save()
		delivery.submit()
		baby = delivery.newborns[0]
		self.assertEqual(baby.low_birth_weight, 1)
		self.assertEqual(baby.low_apgar, 0)
		self.assertTrue(baby.baby_patient)
		self.assertEqual(frappe.db.get_value("Delivery Newborn", baby.name, "baby_patient"), baby.baby_patient)
		child = frappe.get_doc("Patient", baby.baby_patient)
		self.assertEqual(getdate(child.dob), getdate(get_datetime(delivery.delivery_datetime)))
		self.assertEqual(child.sex, "Male")
		self.assertEqual(child.shifa_mother_name, mother.patient_name)
		self.assertEqual([(r.relation, r.patient) for r in child.patient_relation], [("Mother", mother.name)])
		pregnancy.reload()
		self.assertEqual(pregnancy.status, "Gave Birth")
		self.assertEqual(pregnancy.para, 1)
		self.assertEqual(pregnancy.living_children, 1)
		# 400 ml after a vaginal birth is not a haemorrhage, 500 is
		vaginal = frappe.get_doc(
			{"doctype": "Delivery Record", "pregnancy": self.pregnancy(make_mother(), 270).name, "blood_loss_ml": 400}
		).insert()
		self.assertEqual(vaginal.pph, 0)
		vaginal.blood_loss_ml = 500
		vaginal.save()
		self.assertEqual(vaginal.pph, 1)
		vaginal.append("newborns", {"sex": "Female", "apgar_1": 11})
		self.assertRaises(frappe.ValidationError, vaginal.save)

	def test_antenatal_visit_from_the_encounter(self):
		mother = make_mother()
		encounter = make_encounter(mother, self.practitioner)
		frappe.get_doc(
			{
				"doctype": "Vital Signs",
				"patient": mother.name,
				"encounter": encounter.name,
				"signs_date": nowdate(),
				"bp_systolic": "120",
				"bp_diastolic": "80",
				"weight": 70,
			}
		).insert(ignore_permissions=True).submit()
		self.assertEqual(frappe.call("shifa.specialty.obstetrics.antenatal_visit", encounter=encounter.name)["new"], 1)
		pregnancy = self.pregnancy(mother, days=290, practitioner=self.practitioner.name)
		result = frappe.call("shifa.specialty.obstetrics.antenatal_visit", encounter=encounter.name)
		self.assertEqual(result["pregnancy"], pregnancy.name)
		frappe.call("shifa.specialty.obstetrics.antenatal_visit", encounter=encounter.name)
		pregnancy.reload()
		self.assertEqual(len(pregnancy.visits), 1)
		self.assertEqual(pregnancy.visits[0].systolic_bp, 120)
		self.assertEqual(pregnancy.visits[0].weight, 70)
		# past 41 weeks: one note, however often the job runs
		post_term_alerts()
		post_term_alerts()
		notes = frappe.get_all(
			"Comment",
			filters={"reference_doctype": "Pregnancy", "reference_name": pregnancy.name, "content": ("like", "%41%")},
		)
		self.assertEqual(len(notes), 1)

	def test_status_buttons_and_antenatal_card(self):
		pregnancy = self.pregnancy(make_mother(), days=120)
		pregnancy.append("visits", {"visit_date": nowdate(), "systolic_bp": 110, "diastolic_bp": 70, "fundal_height": 17})
		pregnancy.save()
		self.assertEqual(frappe.get_meta("Pregnancy").default_print_format, ANTENATAL_PRINT_FORMAT)
		html = render(pregnancy)
		self.assertIn('dir="rtl"', html)
		self.assertIn(pregnancy.patient_name, html)
		self.assertIn("17+1", html)
		pregnancy.set_status("Miscarriage")
		self.assertEqual(pregnancy.gestational_age, "")
		pregnancy.set_status("Ongoing")
		self.assertRaises(frappe.ValidationError, pregnancy.set_status, "Gave Birth")

	def test_only_women(self):
		man = frappe.get_doc({"doctype": "Patient", "first_name": f"رجل {frappe.generate_hash(length=4)}", "sex": "Male"}).insert(
			ignore_permissions=True
		)
		self.assertRaises(frappe.ValidationError, self.pregnancy, man)

	def test_a_nurse_records_the_pregnancy_and_the_delivery(self):
		mother = make_mother()
		frappe.set_user(self.nurse)
		pregnancy = self.pregnancy(mother, days=270)
		pregnancy.append("visits", {"visit_date": nowdate(), "systolic_bp": 120, "diastolic_bp": 75})
		pregnancy.save()
		delivery = frappe.get_doc(
			{"doctype": "Delivery Record", "pregnancy": pregnancy.name, "newborns": [{"sex": "Female", "birth_weight": 3200}]}
		).insert()
		delivery.submit()
		self.assertTrue(delivery.newborns[0].baby_patient)
		self.assertEqual(frappe.db.get_value("Pregnancy", pregnancy.name, "status"), "Gave Birth")
