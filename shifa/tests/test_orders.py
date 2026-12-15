import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import nowdate

from shifa.laboratory.orders import DEFAULT_SAMPLE, setup_lab_orders
from shifa.overrides.patient_encounter import setup_encounter_fields
from shifa.setup.outpatient import APPOINTMENT_TYPES, setup_outpatient
from shifa.setup.radiology import EXAMS, setup_radiology
from shifa.tests.test_accounts import company, make_patient, make_practitioner


def lab_template():
	name = f"FBS {frappe.generate_hash(length=4)}"
	return frappe.get_doc(
		{
			"doctype": "Lab Test Template",
			"lab_test_name": name,
			"lab_test_code": name,
			"lab_test_template_type": "Single",
			"department": frappe.db.get_value("Medical Department", {}, "name"),
			"lab_test_group": frappe.db.get_value("Item Group", {"is_group": 0}, "name"),
			"lab_test_rate": 5000,
			"is_billable": 1,
		}
	).insert(ignore_permissions=True)


class TestEncounterOrders(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_outpatient()
		setup_radiology()
		setup_encounter_fields()
		setup_lab_orders()

	def encounter(self, **tables):
		doc = frappe.get_doc(
			{
				"doctype": "Patient Encounter",
				"patient": make_patient().name,
				"practitioner": make_practitioner().name,
				"appointment_type": APPOINTMENT_TYPES[0][0],
				"encounter_date": nowdate(),
				"company": company(),
				**tables,
			}
		)
		doc.insert(ignore_permissions=True)
		doc.submit()
		return doc

	def pay_after(self, value):
		previous = frappe.db.get_single_value("Shifa Settings", "outpatient_pay_first")
		frappe.db.set_single_value("Shifa Settings", "outpatient_pay_first", value)
		self.addCleanup(frappe.db.set_single_value, "Shifa Settings", "outpatient_pay_first", previous)

	def test_lab_order_reaches_the_lab_with_its_sample(self):
		self.pay_after(0)
		template = lab_template()
		self.assertEqual(template.sample, DEFAULT_SAMPLE)
		encounter = self.encounter(lab_test_prescription=[{"lab_test_code": template.name}])
		order = encounter.lab_test_prescription[0].service_request
		self.assertTrue(order)
		lab_test = frappe.db.get_value("Lab Test", {"service_request": order}, ["name", "sample"], as_dict=True)
		self.assertTrue(lab_test, "the lab test is made from the doctor's order")
		self.assertTrue(lab_test.sample, "and its sample is waiting to be collected")
		self.assertEqual(frappe.db.get_value("Sample Collection", lab_test.sample, "docstatus"), 0)

	def test_clinic_lab_order_waits_for_the_cashier(self):
		from shifa.laboratory.orders import make_lab_test_for_order, refuse_unpaid, waits_for_payment

		self.pay_after(1)
		encounter = self.encounter(lab_test_prescription=[{"lab_test_code": lab_template().name}])
		order = encounter.lab_test_prescription[0].service_request
		self.assertTrue(waits_for_payment(order))
		self.assertFalse(frappe.db.exists("Lab Test", {"service_request": order}), "no test before payment")
		self.assertRaises(frappe.ValidationError, refuse_unpaid, frappe._dict(service_request=order))

		# the cashier's invoice marks the order billed; submitting it releases the test
		frappe.db.set_value("Service Request", order, "billing_status", "Invoiced")
		self.assertFalse(waits_for_payment(order))
		make_lab_test_for_order(frappe.get_doc("Service Request", order))
		self.assertTrue(frappe.db.exists("Lab Test", {"service_request": order}))

	def test_emergency_and_inpatient_orders_go_ahead(self):
		from shifa.laboratory.orders import waits_for_payment

		self.pay_after(1)
		self.assertFalse(waits_for_payment({"billing_status": "Pending", "emergency_record": "HLC-ED-1"}))
		self.assertFalse(waits_for_payment({"billing_status": "Pending", "inpatient_record": "HLC-INP-1"}))
		self.assertTrue(waits_for_payment({"billing_status": "Pending"}))
		self.pay_after(0)
		self.assertFalse(waits_for_payment({"billing_status": "Pending"}))

	def test_imaging_has_its_own_table(self):
		encounter = self.encounter(shifa_imaging_prescription=[{"observation_template": EXAMS[0][0]}])
		self.assertEqual(encounter.patient_name, frappe.db.get_value("Patient", encounter.patient, "patient_name"))
		self.assertTrue(encounter.title.startswith(encounter.patient_name))
		order = frappe.db.get_value(
			"Lab Prescription", {"parent": encounter.name, "parentfield": "shifa_imaging_prescription"}, "service_request"
		)
		self.assertTrue(order)
		self.assertEqual(
			frappe.db.get_value("Service Request", order, ["template_dt", "template_dn"]),
			("Observation Template", EXAMS[0][0]),
		)

	def test_imaging_row_needs_an_exam(self):
		self.assertRaises(
			frappe.ValidationError, self.encounter, shifa_imaging_prescription=[{"note": "chest"}]
		)


class TestLabRowSplit(IntegrationTestCase):
	def test_lab_test_and_other_test_become_two_rows(self):
		from shifa.overrides.patient_encounter import split_lab_rows

		encounter = frappe.new_doc("Patient Encounter")
		encounter.append("lab_test_prescription", {"lab_test_code": "CBC", "observation_template": "SpO2"})
		split_lab_rows(encounter)
		rows = encounter.lab_test_prescription
		self.assertEqual([(r.lab_test_code, r.observation_template) for r in rows], [("CBC", None), (None, "SpO2")])
		self.assertEqual([r.idx for r in rows], [1, 2])

	def test_submitted_lab_test_collects_its_sample(self):
		self.pay_after(0)
		encounter = self.encounter(lab_test_prescription=[{"lab_test_code": lab_template().name}])
		order = encounter.lab_test_prescription[0].service_request
		lab_test = frappe.get_doc("Lab Test", {"service_request": order})
		self.assertEqual(frappe.db.get_value("Sample Collection", lab_test.sample, "status"), "Pending")

		for row in lab_test.normal_test_items:
			row.result_value = "90"
		lab_test.submit()
		sample = frappe.db.get_value("Sample Collection", lab_test.sample, ["docstatus", "status"], as_dict=True)
		self.assertEqual(sample.docstatus, 1, "a test with a result had its sample drawn")
		self.assertEqual(sample.status, "Collected", "so it leaves Samples To Collect")

	def test_submitted_sample_without_rows_is_collected(self):
		sample = frappe.get_doc(
			{
				"doctype": "Sample Collection",
				"patient": make_patient().name,
				"sample": DEFAULT_SAMPLE,
				"sample_qty": 1,
				"company": company(),
			}
		).insert(ignore_permissions=True)
		self.assertEqual(sample.status, "Pending")
		sample.submit()
		self.assertEqual(sample.status, "Collected")
		self.assertTrue(sample.collected_time)
