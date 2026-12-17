import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, nowdate

from shifa.overrides.medication import drug_code_for
from shifa.pharmacy.safety import check_medication_order
from shifa.setup.clinical_lists import setup_dosages
from shifa.setup.drug_safety import setup_drug_safety
from shifa.setup.outpatient import APPOINTMENT_TYPES, setup_outpatient
from shifa.setup.stores import pharmacy_warehouse, setup_hospital_stores
from shifa.shifa.report.controlled_drugs_register.controlled_drugs_register import execute as register
from shifa.tests.test_accounts import company, make_patient, make_practitioner
from shifa.tests.test_dispensing import dispense
from shifa.tests.test_near_expiry import make_medicine, receive_batch


def medication(generic_name):
	"""An orderable medication with its own pharmacy item."""
	existing = frappe.db.get_value("Medication", {"generic_name": generic_name}, "name")
	if existing:
		return existing
	for doctype, field, value in (("Dosage Form", "dosage_form", "Tablet"), ("UOM", "uom_name", "mg")):
		if not frappe.db.exists(doctype, value):
			frappe.get_doc({"doctype": doctype, field: value}).insert(ignore_permissions=True)
	if not frappe.db.exists("Medication Class", "_Test Shifa Class"):
		frappe.get_doc({"doctype": "Medication Class", "medication_class": "_Test Shifa Class"}).insert(
			ignore_permissions=True
		)
	doc = frappe.get_doc(
		{
			"doctype": "Medication",
			"generic_name": generic_name,
			"strength": 500,
			"strength_uom": "mg",
			"dosage_form": "Tablet",
			"medication_class": "_Test Shifa Class",
			"is_orderable": 1,
		}
	).insert(ignore_permissions=True)
	return doc.name


class TestDrugSafety(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_outpatient()
		setup_dosages()
		setup_drug_safety()
		cls.period = frappe.db.get_value("Prescription Duration", {}, "name")
		cls.practitioner = make_practitioner().name

	def encounter(self, patient, *generics, **values):
		rows = []
		for generic in generics:
			name = medication(generic)
			rows.append(
				{"medication": name, "drug_code": drug_code_for(name), "dosage_form": "Tablet", "period": self.period}
			)
		doc = frappe.get_doc(
			{
				"doctype": "Patient Encounter",
				"patient": patient.name,
				"practitioner": self.practitioner,
				"appointment_type": APPOINTMENT_TYPES[0][0],
				"encounter_date": nowdate(),
				"company": company(),
				"drug_prescription": rows,
				**values,
			}
		)
		return doc.insert(ignore_permissions=True)

	def allergic_patient(self, allergy="Penicillin"):
		patient = make_patient()
		frappe.get_doc(
			{
				"doctype": "Patient Allergy",
				"patient": patient.name,
				"allergy": allergy,
				"status": "Active",
				"severity": "Major",
				"recorded_on": nowdate(),
			}
		).insert(ignore_permissions=True)
		return patient

	def test_seeded_interactions_and_allergies(self):
		self.assertGreaterEqual(frappe.db.count("Drug Interaction"), 10)
		self.assertEqual(
			frappe.db.get_value("Drug Interaction", {"ingredient_a": "Warfarin", "ingredient_b": "Aspirin"}, "severity"),
			"Major",
		)
		self.assertIn("بنسلين", frappe.db.get_value("Allergy", "Penicillin", "shifa_allergy_ingredients"))

	def test_allergy_blocks_until_the_doctor_overrides_with_a_reason(self):
		patient = self.allergic_patient()
		with self.assertRaises(frappe.ValidationError):
			self.encounter(patient, "Amoxicillin")
		with self.assertRaises(frappe.ValidationError):
			self.encounter(patient, "Amoxicillin", shifa_override_drug_alerts=1)
		doc = self.encounter(
			patient, "Amoxicillin", shifa_override_drug_alerts=1, shifa_override_reason="Desensitised, monitored"
		)
		self.assertIn("Amoxicillin", doc.shifa_drug_alerts)
		self.assertEqual(doc.shifa_override_by, "Administrator")

	def test_allergy_typed_in_arabic_on_the_patient(self):
		patient = make_patient()
		patient.db_set("allergies", "بنسلين")
		with self.assertRaises(frappe.ValidationError):
			self.encounter(patient, "Amoxicillin")
		# a medicine of another family is fine
		self.assertFalse(self.encounter(patient, "Paracetamol").shifa_drug_alerts)

	def test_major_interaction_blocks_and_moderate_warns(self):
		with self.assertRaises(frappe.ValidationError):
			self.encounter(make_patient(), "Warfarin", "Aspirin")
		doc = self.encounter(make_patient(), "Ibuprofen", "Aspirin")
		self.assertIn("Ibuprofen", doc.shifa_drug_alerts)
		self.assertFalse(doc.shifa_override_by)
		self.assertFalse(self.encounter(make_patient(), "Paracetamol").shifa_drug_alerts)

	def test_combination_medicine_is_checked_by_each_ingredient(self):
		with self.assertRaises(frappe.ValidationError):
			self.encounter(make_patient(), "Amoxicillin + Clavulanic Acid", "Methotrexate")

	def test_same_ingredient_twice_warns(self):
		doc = self.encounter(make_patient(), "Amoxicillin", "Amoxicillin + Clavulanic Acid")
		self.assertIn("amoxicillin", doc.shifa_drug_alerts)

	def test_ward_medication_order_is_checked(self):
		patient = make_patient()
		order = frappe.get_doc(
			{
				"doctype": "Inpatient Medication Order",
				"patient": patient.name,
				"medication_orders": [
					{"drug": drug_code_for(medication("Warfarin"))},
					{"drug": drug_code_for(medication("Aspirin"))},
					{"drug": drug_code_for(medication("Aspirin"))},
				],
			}
		)
		with self.assertRaises(frappe.ValidationError):
			check_medication_order(order)
		order.shifa_override_drug_alerts = 1
		order.shifa_override_reason = "Cardiology advice"
		check_medication_order(order)
		self.assertIn("Warfarin", order.shifa_drug_alerts)

		# an order made from an encounter keeps the override the doctor gave there
		encounter = self.encounter(
			patient, "Warfarin", "Aspirin", shifa_override_drug_alerts=1, shifa_override_reason="Cardiology advice"
		)
		order.update({"patient_encounter": encounter.name, "shifa_override_drug_alerts": 0, "shifa_override_reason": None})
		check_medication_order(order)
		self.assertEqual(order.shifa_override_reason, "Cardiology advice")

	def test_interaction_recorded_once(self):
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{"doctype": "Drug Interaction", "ingredient_a": "aspirin", "ingredient_b": "warfarin", "severity": "Minor"}
			).insert(ignore_permissions=True)


class TestControlledDrugsRegister(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_hospital_stores()
		setup_drug_safety()
		cls.pharmacy = pharmacy_warehouse(company())

	def stocked_item(self, controlled):
		item = f"Med {frappe.generate_hash(length=5)}"
		make_medicine(item)
		frappe.db.set_value("Item", item, "shifa_controlled_drug", controlled)
		batch = f"B-{frappe.generate_hash(length=5)}"
		receive_batch(item, batch, add_days(nowdate(), 400), 20, self.pharmacy)
		return item, batch

	def test_dispensed_controlled_drugs_are_listed(self):
		morphine, batch = self.stocked_item(1)
		plain, _ = self.stocked_item(0)
		patient = make_patient()
		dispense(patient, morphine, 3)
		dispense(patient, plain, 2)
		_columns, rows = register({"company": company(), "from_date": nowdate(), "to_date": nowdate()})
		mine = [r for r in rows if r.patient == patient.name]
		self.assertEqual([r.item_code for r in mine], [morphine])
		self.assertEqual(mine[0].qty, 3)
		self.assertEqual(mine[0].batch_no, batch)
		self.assertEqual(mine[0].balance_qty, 17)
		_columns, rows = register({"from_date": nowdate(), "to_date": nowdate(), "patient": patient.name})
		self.assertEqual(len(rows), 1)
