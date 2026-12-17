import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, flt, now_datetime, nowdate

from shifa.accounts.payments import ensure_customer
from shifa.inpatient.icu import gcs_total, mean_arterial_pressure, unbilled_ventilator_days, ventilator_days
from shifa.inpatient.ward import create_ward
from shifa.setup.icu import ICU_UNIT_TYPE, VENTILATOR_ITEM, setup_icu
from shifa.setup.inpatient import UNIT_TYPES, setup_inpatient
from shifa.setup.staff import create_staff_user, setup_staff_profiles
from shifa.shifa.report.icu_board.icu_board import execute as icu_board
from shifa.shifa.report.inpatient_statement.inpatient_statement import execute as statement
from shifa.tests.test_staff import unique_username

VENT_RATE = 150000


def company():
	return frappe.db.get_value("Company", {}, "name")


class TestICU(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_inpatient()
		setup_icu()
		setup_staff_profiles()
		price_list = frappe.db.get_single_value("Selling Settings", "selling_price_list")
		price = frappe.db.get_value("Item Price", {"item_code": VENTILATOR_ITEM, "price_list": price_list})
		if price:
			frappe.db.set_value("Item Price", price, "price_list_rate", VENT_RATE)
		else:
			frappe.get_doc(
				{"doctype": "Item Price", "item_code": VENTILATOR_ITEM, "price_list": price_list, "price_list_rate": VENT_RATE}
			).insert(ignore_permissions=True)
		frappe.set_user("Administrator")
		cls.practitioner = frappe.get_doc(
			{"doctype": "Healthcare Practitioner", "first_name": f"د. عناية {frappe.generate_hash(length=4)}"}
		).insert(ignore_permissions=True)
		cls.doctor_user = create_staff_user(
			"طبيب عناية", unique_username(), "طبيب", practitioner=cls.practitioner.name
		)["user"]
		cls.nurse = create_staff_user("ممرض عناية", unique_username(), "ممرض")["user"]

	def setUp(self):
		frappe.set_user("Administrator")

	def admit(self, unit_type=ICU_UNIT_TYPE):
		ward = create_ward(f"عناية {frappe.generate_hash(length=4)}", unit_type, 1, company())
		patient = frappe.get_doc(
			{"doctype": "Patient", "first_name": f"مريض عناية {frappe.generate_hash(length=4)}", "sex": "Male"}
		).insert(ignore_permissions=True)
		record = frappe.get_doc(
			{
				"doctype": "Inpatient Record",
				"patient": patient.name,
				"company": company(),
				"scheduled_date": nowdate(),
				"expected_length_of_stay": 3,
				"primary_practitioner": self.practitioner.name,
			}
		).insert(ignore_permissions=True)
		record.admit(ward["beds"][0], add_to_date(now_datetime(), hours=-2))
		record.reload()
		return record, ward

	def reading(self, record, **values):
		return frappe.get_doc({"doctype": "ICU Flowsheet", "inpatient_record": record.name, **values}).insert()

	def test_formulas(self):
		self.assertEqual(mean_arterial_pressure(80, 45), 57)
		self.assertEqual(mean_arterial_pressure(120, 80), 93)
		self.assertEqual(mean_arterial_pressure(120, 0), 0)
		self.assertEqual(gcs_total("1", "1", "4"), 6)
		self.assertEqual(gcs_total("4", "5", "6"), 15)
		self.assertEqual(gcs_total("4", None, "6"), 0)

	def test_icu_bed_type_is_marked(self):
		self.assertEqual(frappe.db.get_value("Healthcare Service Unit Type", ICU_UNIT_TYPE, "shifa_intensive_care"), 1)
		self.assertEqual(frappe.db.get_single_value("Shifa Settings", "ventilator_item"), VENTILATOR_ITEM)

	def test_chart_and_alert(self):
		record, ward = self.admit()
		frappe.set_user(self.nurse)
		entry = self.reading(
			record,
			systolic_bp=80,
			diastolic_bp=45,
			heart_rate=120,
			spo2=86,
			ventilation="Invasive Mechanical Ventilation",
			gcs_eye="1",
			gcs_verbal="1",
			gcs_motor="4",
		)
		frappe.set_user("Administrator")
		self.assertEqual(entry.mean_arterial_pressure, 57)
		self.assertEqual(entry.gcs_total, 6)
		self.assertTrue(entry.is_critical)
		self.assertIn("GCS 6", entry.critical_reason)
		self.assertEqual(entry.service_unit, ward["beds"][0])
		self.assertEqual(entry.recorded_by, self.nurse)
		self.assertEqual(ventilator_days(record.name), 1)
		# the attending doctor is told: bell notification and a to-do on the admission
		self.assertTrue(
			frappe.db.exists("Notification Log", {"for_user": self.doctor_user, "document_name": record.name})
		)
		self.assertTrue(
			frappe.db.exists("ToDo", {"allocated_to": self.doctor_user, "reference_name": record.name, "status": "Open"})
		)
		normal = self.reading(record, systolic_bp=120, diastolic_bp=80, heart_rate=80, spo2=98)
		self.assertFalse(normal.is_critical)

		_cols, rows, _m, _c, summary = icu_board({"ward": ward["ward"]})
		self.assertEqual(len(rows), 1)
		self.assertEqual(rows[0].inpatient_record, record.name)
		self.assertEqual(rows[0].heart_rate, 80)  # the last reading
		self.assertFalse(rows[0].on_ventilator)
		self.assertEqual(rows[0].ventilator_days, 1)
		self.assertEqual(summary[0]["value"], 1)

	def test_critical_limits(self):
		record, _ward = self.admit()
		for values, expected in (
			({"temperature": 39.6}, "↑"),
			({"temperature": 34.9}, "↓"),
			({"respiratory_rate": 36}, "↑"),
			({"heart_rate": 39}, "↓"),
			({"systolic_bp": 200, "diastolic_bp": 100}, "↑"),  # MAP 133
		):
			entry = self.reading(record, **values)
			self.assertTrue(entry.is_critical, values)
			self.assertIn(expected, entry.critical_reason)
		ok = self.reading(record, temperature=39.5, respiratory_rate=35, heart_rate=40, spo2=90, gcs_eye="3", gcs_verbal="3", gcs_motor="3")
		self.assertFalse(ok.is_critical)

	def test_sofa(self):
		record, _ward = self.admit()
		frappe.set_user(self.doctor_user)
		sofa = frappe.get_doc(
			{
				"doctype": "SOFA Score",
				"inpatient_record": record.name,
				"pao2": 90,
				"fio2": 50,
				"respiratory_support": 1,
				"platelets": 120,
				"bilirubin": 1.4,
				"mean_arterial_pressure": 76,
				"cardio_support": "Dopamine > 5 or Adrenaline/Noradrenaline ≤ 0.1",
				"gcs": 8,
				"creatinine": 1.6,
			}
		).insert()
		frappe.set_user("Administrator")
		# P/F 180 ventilated -> 3, plt 1, bili 1, cardio 3, GCS 8 -> 3, creat 1 = 12
		self.assertEqual(sofa.pf_ratio, 180)
		self.assertEqual(
			(
				sofa.score_respiration,
				sofa.score_coagulation,
				sofa.score_liver,
				sofa.score_cardiovascular,
				sofa.score_cns,
				sofa.score_renal,
			),
			(3, 1, 1, 3, 3, 1),
		)
		self.assertEqual(sofa.total_score, 12)
		healthy = frappe.get_doc({"doctype": "SOFA Score", "inpatient_record": record.name, "pao2": 95, "fio2": 21}).insert()
		self.assertEqual(healthy.total_score, 0)
		not_vent = frappe.get_doc(
			{"doctype": "SOFA Score", "inpatient_record": record.name, "pao2": 60, "fio2": 100, "urine_output_24h": 150}
		).insert()
		self.assertEqual(not_vent.score_respiration, 2)
		self.assertEqual(not_vent.score_renal, 4)
		low_map = frappe.get_doc({"doctype": "SOFA Score", "inpatient_record": record.name, "mean_arterial_pressure": 65}).insert()
		self.assertEqual(low_map.score_cardiovascular, 1)
		# the nurse reads the score; the doctor writes it
		self.assertFalse(frappe.has_permission("SOFA Score", "create", user=self.nurse))
		self.assertTrue(frappe.has_permission("SOFA Score", "read", user=self.nurse))

	def test_ventilator_billing(self):
		record, _ward = self.admit()
		self.reading(record, ventilation="Invasive Mechanical Ventilation", fio2=40, peep=5)
		self.reading(record, ventilation="Invasive Mechanical Ventilation", fio2=35, peep=5)  # same day
		self.assertEqual(ventilator_days(record.name), 1)

		lines = unbilled_ventilator_days(record.patient, company())
		self.assertEqual(len(lines), 1)
		self.assertEqual(lines[0]["service"], VENTILATOR_ITEM)
		self.assertEqual(flt(lines[0]["rate"]), VENT_RATE)

		_cols, rows, _m, _c, summary = statement({"inpatient_record": record.name})
		vent = next(r for r in rows if r.reference == VENTILATOR_ITEM)
		self.assertEqual((vent.qty, flt(vent.outstanding)), (1, VENT_RATE))
		self.assertIn(VENT_RATE, [flt(s["value"]) for s in summary])

		# discharge waits for the ventilator day to be billed
		from shifa.surgery.charges import refuse_discharge_with_unbilled_charges

		frappe.db.set_single_value("Healthcare Settings", "allow_discharge_despite_unbilled_services", 0)
		doc = frappe.get_doc("Inpatient Record", record.name)
		doc.status = "Discharged"
		self.assertRaises(frappe.ValidationError, refuse_discharge_with_unbilled_charges, doc)

		invoice = frappe.get_doc(
			{
				"doctype": "Sales Invoice",
				"company": company(),
				"customer": ensure_customer(record.patient),
				"patient": record.patient,
				"posting_date": nowdate(),
				"due_date": nowdate(),
				"items": [
					{
						"item_code": VENTILATOR_ITEM,
						"qty": 1,
						"rate": VENT_RATE,
						"reference_dt": "ICU Ventilator Day",
						"reference_dn": lines[0]["reference_name"],
					}
				],
			}
		).insert(ignore_permissions=True)
		invoice.submit()
		self.assertEqual(frappe.db.get_value("ICU Ventilator Day", lines[0]["reference_name"], "invoiced"), 1)
		self.assertEqual(unbilled_ventilator_days(record.patient, company()), [])
		refuse_discharge_with_unbilled_charges(doc)
		invoice.cancel()
		self.assertEqual(frappe.db.get_value("ICU Ventilator Day", lines[0]["reference_name"], "invoiced"), 0)

	def test_day_off_the_ventilator_is_not_counted(self):
		record, _ward = self.admit()
		entry = self.reading(record, ventilation="Invasive Mechanical Ventilation")
		self.assertEqual(ventilator_days(record.name), 1)
		entry.ventilation = "Face Mask"
		entry.save()
		self.assertEqual(ventilator_days(record.name), 0)
		self.reading(record, ventilation="Non-Invasive (CPAP/BiPAP)")
		self.assertEqual(ventilator_days(record.name), 0)

	def test_only_admitted_patients_and_icu_beds(self):
		record, _ward = self.admit()
		frappe.db.set_value("Inpatient Record", record.name, "status", "Discharged")
		self.assertRaises(frappe.ValidationError, self.reading, record, heart_rate=80)
		# a patient in a general ward is not on the ICU board
		_general, ward = self.admit(UNIT_TYPES[0][0])
		_cols, rows, *_ = icu_board({"ward": ward["ward"]})
		self.assertEqual(rows, [])
