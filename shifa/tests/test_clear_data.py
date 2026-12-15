import frappe
from frappe.tests import IntegrationTestCase

from shifa.overrides.patient import FILE_NUMBER_SERIES
from shifa.setup.clear_data import TRANSACTIONS, clear_patients_and_transactions, start_clear


class TestClearPatientsAndTransactions(IntegrationTestCase):
	def test_only_the_system_manager_clears(self):
		frappe.set_user("Guest")
		try:
			self.assertRaises(frappe.PermissionError, start_clear, "تصفير")
		finally:
			frappe.set_user("Administrator")

	def test_refused_without_the_confirm_word(self):
		self.assertRaises(frappe.ValidationError, start_clear, "yes")

	def test_clears_patients_and_keeps_the_setup(self):
		patient = frappe.get_doc(
			{"doctype": "Patient", "first_name": f"تجربة {frappe.generate_hash(length=4)}", "sex": "Male", "mobile": "07701112233"}
		).insert(ignore_permissions=True)
		frappe.get_doc({"doctype": "Vital Signs", "patient": patient.name, "signs_date": frappe.utils.nowdate(), "temperature": "37"}).insert(
			ignore_permissions=True
		)
		kept = {dt: frappe.db.count(dt) for dt in ("Company", "Account", "Item", "Healthcare Practitioner", "Healthcare Service Unit")}

		result = clear_patients_and_transactions(backup=False, commit=False)

		self.assertGreaterEqual(result["deleted"]["Patient"], 1)
		self.assertFalse(frappe.db.count("Patient"))
		self.assertFalse(frappe.db.count("Vital Signs"))
		self.assertFalse(frappe.db.exists("Dynamic Link", {"link_doctype": "Patient"}))
		if patient.customer:
			self.assertFalse(frappe.db.exists("Customer", patient.customer))
		self.assertFalse(frappe.db.sql("select current from tabSeries where name = %s", FILE_NUMBER_SERIES)[0][0])
		for doctype, count in kept.items():
			self.assertEqual(frappe.db.count(doctype), count, doctype)

	def test_every_listed_doctype_is_a_document_type(self):
		self.assertEqual(len(TRANSACTIONS), len(set(TRANSACTIONS)))
		for doctype in TRANSACTIONS:
			if frappe.db.exists("DocType", doctype):
				meta = frappe.get_meta(doctype)
				self.assertFalse(meta.issingle or meta.istable, doctype)
