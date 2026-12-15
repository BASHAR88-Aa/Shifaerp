import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, flt, now_datetime

from shifa.setup.emergency import ED_BEDS, ED_WARD, EMERGENCY_ITEM, setup_emergency
from shifa.setup.radiology import DEPARTMENT, EXAMS, PRINT_FORMAT, setup_radiology
from shifa.shifa.report.emergency_times.emergency_times import execute as emergency_times
from shifa.shifa.report.radiology_worklist.radiology_worklist import execute as worklist
from shifa.tests.test_accounts import make_patient, make_practitioner

ED_FEE = 25000


def company():
	return frappe.db.get_value("Company", {}, "name")


def emergency_record(patient, arrived_hours_ago=2, practitioner=None):
	return frappe.get_doc(
		{
			"doctype": "Emergency Record",
			"patient": patient.name,
			"company": company(),
			"arrival_datetime": add_to_date(now_datetime(), hours=-arrived_hours_ago),
			"arrival_mode": "Ambulance",
			"chief_complaint": "ألم صدر",
			"attending_practitioner": practitioner.name if practitioner else None,
		}
	).insert(ignore_permissions=True)


class TestEmergency(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_emergency()
		price_list = frappe.db.get_single_value("Selling Settings", "selling_price_list") or "Standard Selling"
		frappe.db.delete("Item Price", {"item_code": EMERGENCY_ITEM, "price_list": price_list})
		frappe.get_doc(
			{"doctype": "Item Price", "item_code": EMERGENCY_ITEM, "price_list": price_list, "price_list_rate": ED_FEE}
		).insert(ignore_permissions=True)

	def test_ward_created(self):
		ward = frappe.db.get_value("Healthcare Service Unit", {"healthcare_service_unit_name": ED_WARD, "company": company()})
		self.assertTrue(ward)
		self.assertEqual(frappe.db.count("Healthcare Service Unit", {"parent_healthcare_service_unit": ward}), ED_BEDS)
		setup_emergency()
		self.assertEqual(frappe.db.count("Healthcare Service Unit", {"healthcare_service_unit_name": ED_WARD}), 1)

	def test_emergency_beds_left_out_of_occupancy(self):
		from shifa.management import activity, bed_occupancy
		from shifa.setup.emergency import ED_BED_TYPE

		_occupied, total = bed_occupancy(company())
		all_beds = frappe.db.count("Healthcare Service Unit", {"inpatient_occupancy": 1, "is_group": 0, "company": company()})
		ed_beds = frappe.db.count("Healthcare Service Unit", {"service_unit_type": ED_BED_TYPE, "company": company()})
		self.assertGreaterEqual(ed_beds, ED_BEDS)
		self.assertEqual(total, all_beds - ed_beds)

		# a still-unidentified emergency patient is not a "new patient" yet
		before = activity(company(), frappe.utils.nowdate(), frappe.utils.nowdate()).new_patients
		frappe.get_doc(
			{
				"doctype": "Emergency Record",
				"company": company(),
				"arrival_datetime": now_datetime(),
				"arrival_mode": "Ambulance",
				"patient_description": "مجهول",
			}
		).insert(ignore_permissions=True)
		self.assertEqual(activity(company(), frappe.utils.nowdate(), frappe.utils.nowdate()).new_patients, before)

	def test_ed_fee_replaces_clinic_fee(self):
		record = emergency_record(make_patient(), practitioner=make_practitioner())
		self.assertEqual(record.consultation_item, EMERGENCY_ITEM)
		self.assertEqual(flt(record.consultation_charge), ED_FEE)

	def test_ed_encounter_is_not_billed_again(self):
		from shifa.setup.outpatient import EMERGENCY_APPOINTMENT_TYPE, setup_outpatient

		setup_outpatient()
		practitioner = make_practitioner()
		record = emergency_record(make_patient(), practitioner=practitioner)
		encounter = frappe.get_doc(
			{
				"doctype": "Patient Encounter",
				"patient": record.patient,
				"practitioner": practitioner.name,
				"emergency_record": record.name,
				"encounter_date": frappe.utils.nowdate(),
				"company": company(),
			}
		).insert(ignore_permissions=True)
		encounter.submit()
		# an emergency visit, paid by the ED fee on the Emergency Record, not the doctor's fee too
		self.assertEqual(encounter.appointment_type, EMERGENCY_APPOINTMENT_TYPE)
		self.assertEqual(encounter.invoiced, 1)

		from healthcare.healthcare.utils import get_encounters_to_invoice

		patient = frappe.get_doc("Patient", record.patient)
		self.assertFalse([row for row in get_encounters_to_invoice(patient, company()) if row["reference_name"] == encounter.name])

	def test_unidentified_patient_gets_a_short_name(self):
		record = frappe.get_doc(
			{
				"doctype": "Emergency Record",
				"company": company(),
				"arrival_datetime": now_datetime(),
				"arrival_mode": "Ambulance",
				"patient_description": "رجل مجهول الهوية ~40 سنة، حادث سير",
			}
		).insert(ignore_permissions=True)
		patient = frappe.get_doc("Patient", record.patient)
		self.assertTrue(patient.name.startswith("ER-"))
		self.assertEqual(patient.patient_name, f"{frappe._('Unidentified')} {patient.name.rsplit('-', 1)[-1]}")
		self.assertEqual(record.patient_description, "رجل مجهول الهوية ~40 سنة، حادث سير")
		# the record is titled by the patient's name, not HLC-ED-...
		self.assertEqual(record.patient_name, patient.patient_name)

	def test_times_report(self):
		record = emergency_record(make_patient(), arrived_hours_ago=3)
		record.triage_datetime = add_to_date(record.arrival_datetime, minutes=12)
		record.triage_level = frappe.db.get_value("Triage Level", {}, "name")
		record.disposition = "Admitted"
		record.disposition_datetime = add_to_date(record.arrival_datetime, hours=2, minutes=30)
		record.save(ignore_permissions=True)
		walked_out = emergency_record(make_patient(), arrived_hours_ago=1)
		walked_out.disposition = "Left Without Being Seen"
		walked_out.disposition_datetime = now_datetime()
		walked_out.save(ignore_permissions=True)

		_c, rows, _m, chart, summary = emergency_times({"company": company()})
		by_name = {r.name: r for r in rows}
		self.assertEqual(by_name[record.name].to_triage, 12)
		self.assertEqual(by_name[record.name].stay_hours, 2.5)
		totals = {s["label"]: s["value"] for s in summary}
		self.assertGreaterEqual(totals[frappe._("Admitted")], 1)
		self.assertGreaterEqual(totals[frappe._("Left Without Being Seen")], 1)
		self.assertTrue(chart)


class TestRadiology(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_radiology()

	def test_exams_created_billable(self):
		self.assertTrue(frappe.db.exists("Medical Department", DEPARTMENT))
		for exam, _abbr in EXAMS:
			template = frappe.db.get_value("Observation Template", exam, ["observation_category", "item"], as_dict=True)
			self.assertEqual(template.observation_category, "Imaging")
			self.assertTrue(template.item)
		frappe.clear_cache(doctype="Observation")
		self.assertEqual(frappe.get_meta("Observation").default_print_format, PRINT_FORMAT)

	def test_worklist_stages(self):
		patient = make_patient()
		ed = emergency_record(patient)
		observation = frappe.get_doc(
			{
				"doctype": "Observation",
				"observation_template": EXAMS[0][0],
				"patient": patient.name,
				"company": company(),
				"emergency_record": ed.name,
			}
		).insert(ignore_permissions=True)

		def mine():
			return [r for r in worklist({"company": company()})[1] if r.observation == observation.name]

		self.assertEqual(mine()[0].stage, frappe._("Awaiting Exam"))
		self.assertEqual(mine()[0].source, frappe._("Emergency"))
		observation.db_set("result", "لا توجد علامات التهاب رئوي")
		self.assertEqual(mine()[0].stage, frappe._("Awaiting Report"))
		observation.db_set("status", "Final")
		self.assertFalse(mine())

		html = frappe.get_print("Observation", observation.name, PRINT_FORMAT)
		self.assertIn(EXAMS[0][0], html)
		self.assertIn("لا توجد علامات التهاب رئوي", html)
