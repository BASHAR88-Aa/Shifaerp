import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import nowdate

from shifa.inpatient.ward import _root_service_unit
from shifa.setup.inpatient import UNIT_TYPES, setup_inpatient
from shifa.setup.surgery import setup_surgery
from shifa.shifa.report.theatre_list.theatre_list import execute as theatre_list
from shifa.surgery.checklist import ALL_ITEMS, CHECKLIST, SIGN_IN, SIGN_OUT, TIME_OUT, checklist_progress
from shifa.tests import test_surgery


def tick(doc, *phases):
	for phase in phases:
		for field, _label in CHECKLIST[phase]:
			doc.update({field: 1})


class TestSurgicalChecklist(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_inpatient()
		setup_surgery()
		cls.company = frappe.db.get_value("Company", {}, "name")
		cls.theatre = (
			frappe.get_doc(
				{
					"doctype": "Healthcare Service Unit",
					"healthcare_service_unit_name": f"صالة {frappe.generate_hash(length=4)}",
					"is_group": 0,
					"parent_healthcare_service_unit": _root_service_unit(cls.company),
					"service_unit_type": UNIT_TYPES[-1][0],
					"company": cls.company,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
		cls.template = (
			frappe.get_doc(
				{
					"doctype": "Clinical Procedure Template",
					"template": f"عملية {frappe.generate_hash(length=4)}",
					"item_code": f"SURG-{frappe.generate_hash(length=6)}",
					"item_group": "Services",
					"is_billable": 1,
					"rate": 1000000,
					"description": "test",
					"shifa_operation_category": "Major Operation",
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
		cls.anaesthetist = test_surgery.TestSurgery.practitioner.__func__(cls, "مخدر")
		cls.surgeon = test_surgery.TestSurgery.practitioner.__func__(cls, "جراح")

	make_patient = test_surgery.TestSurgery.make_patient
	procedure = test_surgery.TestSurgery.procedure

	def submitted(self, **values):
		doc = self.procedure(**values)
		doc.insert(ignore_permissions=True)
		doc.submit()
		self.assertEqual(doc.status, "Pending")
		return doc

	def test_items_and_progress_as_in_odoo(self):
		# 5 Sign In + 3 Time Out + 4 Sign Out items, progress rounded to a whole percent
		self.assertEqual([len(CHECKLIST[p]) for p in (SIGN_IN, TIME_OUT, SIGN_OUT)], [5, 3, 4])
		doc = {}
		self.assertEqual(checklist_progress(doc), 0)
		tick(doc, SIGN_IN)
		self.assertEqual(checklist_progress(doc), 42)  # 5 / 12
		tick(doc, TIME_OUT)
		self.assertEqual(checklist_progress(doc), 67)  # 8 / 12
		tick(doc, SIGN_OUT)
		self.assertEqual(checklist_progress(doc), 100)

	def test_start_needs_sign_in_and_time_out_complete_needs_sign_out(self):
		doc = self.submitted(shifa_anaesthetist=self.anaesthetist, shifa_asa_class="ASA II")
		self.assertRaises(frappe.ValidationError, doc.start_procedure)

		tick(doc, SIGN_IN)
		self.assertRaises(frappe.ValidationError, doc.start_procedure)
		# the ticks sent with the refused start are kept
		self.assertEqual(frappe.db.get_value("Clinical Procedure", doc.name, "shifa_sign_in_consent"), 1)
		self.assertEqual(frappe.db.get_value("Clinical Procedure", doc.name, "shifa_checklist_progress"), 42)

		tick(doc, TIME_OUT)
		self.assertEqual(doc.start_procedure(), "success")
		doc.reload()
		self.assertEqual(doc.status, "In Progress")

		self.assertRaises(frappe.ValidationError, doc.complete_procedure)
		doc.reload()
		self.assertEqual(doc.status, "In Progress")
		tick(doc, SIGN_OUT)
		doc.complete_procedure()
		doc.reload()
		self.assertEqual(doc.status, "Completed")
		self.assertEqual(doc.shifa_checklist_progress, 100)
		self.assertTrue(doc.shifa_surgery_charges)

	def test_procedure_outside_theatre_is_not_held(self):
		doc = self.submitted(service_unit=None)
		self.assertEqual(doc.start_procedure(), "success")

	def test_operative_note_fields_and_report(self):
		doc = self.submitted(
			shifa_anaesthetist=self.anaesthetist,
			shifa_anaesthesia_type="Regional Block",
			shifa_asa_class="ASA III",
			shifa_urgency="Emergency",
		)
		doc.shifa_findings = "التهاب الزائدة"
		doc.shifa_complications = "لا يوجد"
		doc.shifa_blood_loss_ml = 150
		tick(doc, SIGN_IN)
		doc.save()
		self.assertEqual(doc.shifa_checklist_progress, 42)

		html = frappe.get_print("Clinical Procedure", doc.name, "Shifa Operation Report")
		self.assertTrue("ASA III" in html and "150" in html, "operative note fields missing from the print")

		rows = {row.name: row for row in theatre_list({"date": nowdate()})[1]}
		self.assertIn(doc.name, rows)
		self.assertEqual(rows[doc.name].asa_class, "ASA III")
		self.assertEqual(rows[doc.name].checklist, 42)
		self.assertEqual(len(ALL_ITEMS), 12)
