import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt, nowdate

from shifa.accounts.payments import ensure_customer
from shifa.overrides.sales_invoice import MEDICATION_COMPLETED, set_pharmacy_stock
from shifa.setup.install import FALLBACK_TIME_ZONE, TIME_ZONE, use_baghdad_time
from shifa.setup.stores import pharmacy_warehouse, setup_hospital_stores
from shifa.shifa.report.inpatient_statement.inpatient_statement import invoiced_days
from shifa.tests.test_accounts import company, make_patient
from shifa.tests.test_near_expiry import make_medicine, receive_batch


def dispense(patient, item_code, qty, reference_dt="Medication Request", reference_dn=None, submit=True):
	invoice = frappe.get_doc(
		{
			"doctype": "Sales Invoice",
			"company": company(),
			"customer": ensure_customer(patient.name),
			"patient": patient.name,
			"posting_date": nowdate(),
			"due_date": nowdate(),
			"items": [
				{"item_code": item_code, "qty": qty, "rate": 250, "reference_dt": reference_dt, "reference_dn": reference_dn}
			],
		}
	)
	invoice.insert(ignore_permissions=True)
	if submit:
		invoice.submit()
	return invoice


class TestDispensing(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_hospital_stores()
		cls.pharmacy = pharmacy_warehouse(company())
		cls.item = f"Med {frappe.generate_hash(length=5)}"
		make_medicine(cls.item)
		receive_batch(cls.item, f"B-{frappe.generate_hash(length=5)}", add_days(nowdate(), 400), 100, cls.pharmacy)

	def stock(self):
		return flt(frappe.db.get_value("Bin", {"item_code": self.item, "warehouse": self.pharmacy}, "actual_qty"))

	def test_prescription_leaves_the_pharmacy_shelf(self):
		before = self.stock()
		invoice = dispense(make_patient(), self.item, 10)
		self.assertEqual(invoice.update_stock, 1)
		self.assertEqual(invoice.items[0].warehouse, self.pharmacy)
		self.assertEqual(self.stock(), before - 10)

	def test_store_picked_by_the_pharmacist_is_kept(self):
		invoice = frappe.new_doc("Sales Invoice")
		invoice.company = company()
		invoice.append("items", {"item_code": self.item, "reference_dt": "Drug Prescription", "warehouse": self.pharmacy})
		set_pharmacy_stock(invoice)
		self.assertEqual(invoice.items[0].warehouse, self.pharmacy)
		other = frappe.new_doc("Sales Invoice")
		other.company = company()
		other.append("items", {"item_code": self.item, "warehouse": "x"})
		set_pharmacy_stock(other)
		self.assertFalse(other.update_stock, "a line that is not a prescription is left alone")

	def make_request(self, patient, quantity=10):
		request = frappe.get_doc(
			{
				"doctype": "Medication Request",
				"patient": patient.name,
				"medication_item": self.item,
				"quantity": quantity,
				"company": company(),
				"order_date": nowdate(),
				"order_time": "09:00:00",
				"dosage_form": frappe.db.get_value("Dosage Form", {}, "name"),
				"dosage": frappe.db.get_value("Prescription Dosage", {}, "name"),
				"status": "active-Medication Request Status",
				"practitioner": frappe.db.get_value("Healthcare Practitioner", {}, "name"),
			}
		)
		request.insert(ignore_permissions=True)
		request.submit()
		return request

	def test_dispense_button_makes_the_invoice(self):
		from shifa.pharmacy.dispense import make_dispense_invoice

		request = self.make_request(make_patient(), quantity=6)
		name = make_dispense_invoice(request.name)["invoice"]
		invoice = frappe.get_doc("Sales Invoice", name)
		self.assertEqual(invoice.docstatus, 0)
		self.assertEqual(invoice.patient, request.patient)
		self.assertEqual(len(invoice.items), 1)
		line = invoice.items[0]
		self.assertEqual((line.item_code, flt(line.qty)), (self.item, 6))
		self.assertEqual((line.reference_dt, line.reference_dn), ("Medication Request", request.name))
		self.assertEqual(invoice.update_stock, 1)
		self.assertEqual(line.warehouse, self.pharmacy)
		# a second click opens the same draft
		self.assertEqual(make_dispense_invoice(request.name)["invoice"], name)
		invoice.submit()
		self.assertEqual(frappe.db.get_value("Medication Request", request.name, "status"), MEDICATION_COMPLETED)
		self.assertRaises(frappe.ValidationError, make_dispense_invoice, request.name)

	def test_dispensed_request_is_completed(self):
		patient = make_patient()
		request = frappe.get_doc(
			{
				"doctype": "Medication Request",
				"patient": patient.name,
				"medication_item": self.item,
				"quantity": 10,
				"company": company(),
				"order_date": nowdate(),
				"order_time": "09:00:00",
				"dosage_form": frappe.db.get_value("Dosage Form", {}, "name"),
				"dosage": frappe.db.get_value("Prescription Dosage", {}, "name"),
				"status": "active-Medication Request Status",
				"practitioner": frappe.db.get_value("Healthcare Practitioner", {}, "name"),
			}
		)
		request.insert(ignore_permissions=True)
		request.submit()
		dispense(patient, self.item, request.quantity, reference_dn=request.name)
		self.assertEqual(frappe.db.get_value("Medication Request", request.name, "status"), MEDICATION_COMPLETED)

	def test_deposit_pays_the_invoice(self):
		patient = make_patient()
		customer = ensure_customer(patient.name)
		deposit = frappe.get_doc(
			{
				"doctype": "Payment Entry",
				"payment_type": "Receive",
				"company": company(),
				"party_type": "Customer",
				"party": customer,
				"paid_amount": 50000,
				"received_amount": 50000,
				"mode_of_payment": frappe.db.get_value("Mode of Payment", {"type": "Cash"}, "name"),
				"paid_to": frappe.db.get_value("Account", {"account_type": "Cash", "company": company(), "is_group": 0}),
			}
		)
		deposit.setup_party_account_field()
		deposit.set_missing_values()
		deposit.insert(ignore_permissions=True)
		deposit.submit()
		invoice = dispense(patient, self.item, 2)
		self.assertEqual(flt(invoice.outstanding_amount), 0)
		self.assertEqual(flt(invoice.total_advance), flt(invoice.grand_total))


class TestSiteDefaults(IntegrationTestCase):
	def test_india_time_becomes_baghdad(self):
		frappe.db.set_single_value("System Settings", "time_zone", FALLBACK_TIME_ZONE)
		use_baghdad_time()
		self.assertEqual(frappe.db.get_single_value("System Settings", "time_zone"), TIME_ZONE)

	def test_users_follow_baghdad_set_by_hand(self):
		frappe.db.set_single_value("System Settings", "time_zone", TIME_ZONE)
		frappe.db.set_value("User", "Administrator", "time_zone", FALLBACK_TIME_ZONE)
		use_baghdad_time()
		self.assertEqual(frappe.db.get_value("User", "Administrator", "time_zone"), TIME_ZONE)

	def test_appointments_open_as_board(self):
		from shifa.setup.forms import setup_default_views

		setup_default_views()
		self.assertEqual(frappe.get_meta("Patient Appointment").default_view, "Kanban")

	def test_dinar_company_is_left_alone(self):
		from shifa.setup.install import BASE_CURRENCY, use_dinar_companies

		company = frappe.get_all("Company", fields=["name", "default_currency"])[0]
		self.assertEqual(company.default_currency, BASE_CURRENCY)
		self.assertNotIn(company.name, use_dinar_companies())

	def test_chosen_time_zone_is_kept(self):
		frappe.db.set_single_value("System Settings", "time_zone", "Asia/Dubai")
		use_baghdad_time()
		self.assertEqual(frappe.db.get_single_value("System Settings", "time_zone"), "Asia/Dubai")
		frappe.db.set_single_value("System Settings", "time_zone", TIME_ZONE)

	def test_lists_name_the_patient(self):
		from shifa.setup.forms import setup_patient_links

		setup_patient_links()
		for doctype in ("Sample Collection", "Inpatient Record"):
			self.assertEqual(frappe.get_meta(doctype).title_field, "patient_name", doctype)

	def test_invoiced_bed_days_are_counted(self):
		self.assertEqual(invoiced_days("no-such-occupancy"), 0)
