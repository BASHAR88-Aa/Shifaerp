import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_to_date, get_first_day, get_last_day, now_datetime, nowdate

from shifa.inpatient.ward import _root_service_unit, create_ward
from shifa.setup.emergency import setup_emergency
from shifa.setup.inpatient import UNIT_TYPES, setup_inpatient
from shifa.setup.outpatient import APPOINTMENT_TYPES, setup_outpatient
from shifa.setup.surgery import setup_surgery
from shifa.shifa.report.downtime_census.downtime_census import execute as downtime_census
from shifa.shifa.report.moh_monthly_statistics.moh_monthly_statistics import age_on
from shifa.shifa.report.moh_monthly_statistics.moh_monthly_statistics import execute as moh_statistics


def company():
	return frappe.db.get_value("Company", {}, "name")


def make_patient(sex="Male", dob="1990-06-01"):
	return frappe.get_doc(
		{"doctype": "Patient", "first_name": f"إحصاء {frappe.generate_hash(length=4)}", "sex": sex, "dob": dob}
	).insert(ignore_permissions=True)


def make_practitioner():
	return frappe.get_doc(
		{"doctype": "Healthcare Practitioner", "first_name": f"د. إحصاء {frappe.generate_hash(length=4)}"}
	).insert(ignore_permissions=True)


class TestMohStatistics(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_outpatient()
		setup_inpatient()
		setup_emergency()
		setup_surgery()
		cls.practitioner = make_practitioner().name
		cls.department = frappe.db.get_value("Medical Department", {}, "name")

	def rows(self):
		_c, rows = moh_statistics({"from_date": get_first_day(nowdate()), "to_date": get_last_day(nowdate()), "company": company()})
		return {(r.section, r.indicator.strip()): r for r in rows}

	def visit(self, patient, date=None):
		doc = frappe.get_doc(
			{
				"doctype": "Patient Appointment",
				"patient": patient.name,
				"practitioner": self.practitioner,
				"department": self.department,
				"appointment_type": APPOINTMENT_TYPES[0][0],
				"appointment_date": nowdate(),
				"appointment_time": "09:00:00",
				"duration": 15,
				"company": company(),
			}
		)
		doc.flags.ignore_mandatory = True
		doc.insert(ignore_permissions=True)
		doc.db_set({"status": "Closed", "appointment_date": date or nowdate()})
		return doc

	def admit(self, patient):
		ward = create_ward(f"إحصاء {frappe.generate_hash(length=4)}", UNIT_TYPES[0][0], 1, company())
		record = frappe.get_doc(
			{
				"doctype": "Inpatient Record",
				"patient": patient.name,
				"company": company(),
				"scheduled_date": nowdate(),
				"expected_length_of_stay": 2,
				"primary_practitioner": self.practitioner,
				"medical_department": self.department,
			}
		).insert(ignore_permissions=True)
		record.admit(ward["beds"][0], add_to_date(now_datetime(), hours=-5))
		record.reload()
		return record, ward

	def test_age_groups(self):
		self.assertEqual(age_on("2026-06-01", "2026-12-01"), 0)
		self.assertEqual(age_on("2020-12-18", "2026-12-17"), 5)
		self.assertEqual(age_on("2020-12-17", "2026-12-17"), 6)

	def test_monthly_statistics(self):
		before = self.rows()
		key = (frappe._("Outpatient Visits"), frappe._("Total Outpatient Visits"))
		visits_before = before[key] if key in before else frappe._dict(total=0, female=0, new=0, follow_up=0, age_0=0)

		# a returning woman (seen before this month) and a new baby boy
		woman = make_patient("Female", "1980-01-01")
		self.visit(woman, add_days(get_first_day(nowdate()), -40))
		self.visit(woman)
		baby = make_patient("Male", add_days(nowdate(), -100))
		self.visit(baby)
		self.admit(make_patient())

		rows = self.rows()
		visits = rows[key]
		self.assertEqual(visits.total - visits_before.total, 2)
		self.assertEqual(visits.female - visits_before.female, 1)
		self.assertEqual(visits.new - visits_before.new, 1)
		self.assertEqual(visits.follow_up - visits_before.follow_up, 1)
		self.assertEqual(visits.age_0 - visits_before.age_0, 1)
		self.assertGreaterEqual(rows[(frappe._("Inpatients"), frappe._("Admissions"))].total, 1)
		self.assertGreater(rows[(frappe._("Inpatients"), frappe._("Beds"))].total, 0)
		self.assertGreater(rows[(frappe._("Inpatients"), frappe._("Occupied Bed-Days"))].total, 0)
		self.assertIn((frappe._("Inpatients"), frappe._("Bed Occupancy Rate (%)")), rows)
		self.assertIn((frappe._("Emergency"), frappe._("Emergency Visits")), rows)

	def test_operations_by_category(self):
		theatre = frappe.get_doc(
			{
				"doctype": "Healthcare Service Unit",
				"healthcare_service_unit_name": f"صالة إحصاء {frappe.generate_hash(length=4)}",
				"is_group": 0,
				"parent_healthcare_service_unit": _root_service_unit(company()),
				"service_unit_type": UNIT_TYPES[-1][0],
				"company": company(),
			}
		).insert(ignore_permissions=True)
		template = frappe.get_doc(
			{
				"doctype": "Clinical Procedure Template",
				"template": f"عملية إحصاء {frappe.generate_hash(length=4)}",
				"item_code": f"MOH-{frappe.generate_hash(length=6)}",
				"item_group": "Services",
				"description": "test",
				"shifa_operation_category": "Major Operation",
			}
		).insert(ignore_permissions=True)
		before = self.rows().get((frappe._("Operations"), frappe._("Major Operation")))
		doc = frappe.get_doc(
			{
				"doctype": "Clinical Procedure",
				"patient": make_patient().name,
				"company": company(),
				"procedure_template": template.name,
				"practitioner": self.practitioner,
				"service_unit": theatre.name,
				"start_date": nowdate(),
				"status": "Completed",
				"docstatus": 1,
			}
		)
		doc.db_insert()
		after = self.rows()[(frappe._("Operations"), frappe._("Major Operation"))]
		self.assertEqual(after.total - (before.total if before else 0), 1)

	def test_downtime_census(self):
		patient = make_patient()
		frappe.db.set_value("Patient", patient.name, "allergies", "بنسلين")
		record, ward = self.admit(patient)
		drug = frappe.db.get_value("Item", {"is_stock_item": 1, "disabled": 0}, "name")
		order = frappe.get_doc(
			{
				"doctype": "Inpatient Medication Order",
				"patient": patient.name,
				"inpatient_record": record.name,
				"company": company(),
				"start_date": nowdate(),
				"status": "Pending",
				"docstatus": 1,
			}
		)
		order.db_insert()
		for hour in ("08:00:00", "20:00:00"):
			entry = order.append(
				"medication_orders",
				{"drug": drug, "dosage": 1, "date": add_days(nowdate(), 1), "time": hour, "is_completed": 0},
			)
			entry.update({"parent": order.name, "parenttype": order.doctype, "parentfield": "medication_orders"})
			entry.db_insert()

		_c, rows, _m, _chart, summary = downtime_census({"company": company(), "ward": ward["ward"]})
		self.assertEqual([r.inpatient_record for r in rows], [record.name])
		row = rows[0]
		self.assertEqual(row.bed, ward["beds"][0])
		self.assertIn("بنسلين", row.allergies)
		self.assertEqual(len(row.medicine_list), 1)
		self.assertEqual(len(row.medicine_list[0]["times"]), 2)
		self.assertEqual(summary[0]["value"], 1)
