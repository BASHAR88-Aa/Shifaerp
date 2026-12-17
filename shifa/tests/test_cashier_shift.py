import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt

from shifa.accounts.payments import receive_payment, refund_payment
from shifa.inpatient.deposit import collect_patient_deposit
from shifa.setup.cashier import SHIFT_PRINT_FORMAT, setup_cashier
from shifa.setup.outpatient import setup_outpatient
from shifa.setup.staff import create_staff_user, setup_staff_profiles
from shifa.setup.usd_cash import USD_MODE_OF_PAYMENT, setup_usd_cash
from shifa.shifa.doctype.cashier_shift.cashier_shift import my_shift, open_my_shift
from shifa.shifa.doctype.shifa_settings.shifa_settings import set_daily_exchange_rate
from shifa.tests.test_accounts import company, make_patient
from shifa.tests.test_consent import render
from shifa.tests.test_staff import unique_username

RATE = 1500


class TestCashierShift(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_outpatient()
		setup_usd_cash()
		setup_staff_profiles()
		setup_cashier()

	def setUp(self):
		frappe.set_user("Administrator")
		set_daily_exchange_rate("USD", "IQD", RATE)
		self.cashier = create_staff_user("كاشير تجربة", unique_username(), "كاشير")["user"]

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.set_single_value("Shifa Settings", "require_cashier_shift", 0)

	def as_cashier(self):
		frappe.set_user(self.cashier)

	def test_shift_counts_receipts_and_refunds_per_currency(self):
		patient = make_patient()
		self.as_cashier()
		shift = open_my_shift(opening_cash_iqd=100000, opening_cash_usd=50)
		self.assertEqual(my_shift(), shift)
		# one open shift per cashier
		self.assertEqual(open_my_shift(), shift)
		self.assertRaises(frappe.ValidationError, frappe.get_doc({"doctype": "Cashier Shift"}).insert)

		dinars = receive_payment(patient.name, 25000, company(), "Cash")
		dollars = receive_payment(patient.name, 20, company(), USD_MODE_OF_PAYMENT)
		refund = refund_payment(patient.name, 5000, company(), "Cash")
		for payment in (dinars, dollars, refund):
			self.assertEqual(frappe.db.get_value("Payment Entry", payment, "shifa_cashier_shift"), shift)

		doc = frappe.get_doc("Cashier Shift", shift)
		doc.save()
		self.assertEqual(doc.payment_count, 3)
		self.assertEqual(flt(doc.received_iqd), 25000)
		self.assertEqual(flt(doc.paid_out_iqd), 5000)
		self.assertEqual(flt(doc.received_usd), 20)
		self.assertEqual(flt(doc.expected_cash_iqd), 120000)
		self.assertEqual(flt(doc.expected_cash_usd), 70)
		by_mode = {(row.mode_of_payment, row.currency): row for row in doc.totals}
		self.assertEqual(by_mode[("Cash", "IQD")].payments, 2)
		self.assertEqual(flt(by_mode[("Cash", "IQD")].net), 20000)
		self.assertEqual(flt(by_mode[(USD_MODE_OF_PAYMENT, "USD")].received), 20)

		doc.close_shift(counted_cash_iqd=119000, counted_cash_usd=70)
		doc.reload()
		self.assertEqual(doc.status, "Closed")
		self.assertTrue(doc.closed_at)
		self.assertEqual(flt(doc.difference_iqd), -1000)
		self.assertEqual(flt(doc.difference_usd), 0)
		self.assertTrue(frappe.db.exists("Comment", {"reference_doctype": "Cashier Shift", "reference_name": shift}))
		self.assertRaises(frappe.ValidationError, doc.close_shift, 0, 0)

		html = render(doc)
		self.assertIn('dir="rtl"', html)
		self.assertIn(dinars, html)
		self.assertEqual(frappe.get_meta("Cashier Shift").default_print_format, SHIFT_PRINT_FORMAT)

		# a closed shift keeps its figures; its notes can still be written
		doc.reload()
		doc.opening_cash_iqd = 1
		self.assertRaises(frappe.ValidationError, doc.save)
		doc.reload()
		doc.notes = "عجز ألف دينار"
		doc.save()

		# the cashier cannot cancel a payment of a closed shift; an accounts manager can
		pe = frappe.get_doc("Payment Entry", dinars)
		self.assertRaises(frappe.ValidationError, pe.cancel)
		frappe.set_user("Administrator")
		frappe.get_doc("Payment Entry", dinars).cancel()

		# no open shift: a new payment belongs to none
		self.as_cashier()
		later = receive_payment(patient.name, 1000, company(), "Cash")
		self.assertFalse(frappe.db.get_value("Payment Entry", later, "shifa_cashier_shift"))

	def test_cashier_sees_only_own_shifts(self):
		self.as_cashier()
		mine = open_my_shift()
		frappe.set_user("Administrator")
		other = create_staff_user("كاشير ثاني", unique_username(), "كاشير")["user"]
		frappe.set_user(other)
		theirs = open_my_shift()
		self.assertNotEqual(mine, theirs)
		self.assertFalse(frappe.has_permission("Cashier Shift", "read", doc=mine, user=other))
		self.assertTrue(frappe.has_permission("Cashier Shift", "read", doc=theirs, user=other))

	def test_open_shift_required_when_switched_on(self):
		frappe.db.set_single_value("Shifa Settings", "require_cashier_shift", 1)
		patient = make_patient()
		self.as_cashier()
		self.assertRaises(frappe.ValidationError, receive_payment, patient.name, 1000, company(), "Cash")
		shift = open_my_shift()
		payment = receive_payment(patient.name, 1000, company(), "Cash")
		self.assertEqual(frappe.db.get_value("Payment Entry", payment, "shifa_cashier_shift"), shift)

	def test_clinic_patient_deposit_and_refund(self):
		patient = make_patient()
		self.as_cashier()
		shift = open_my_shift()
		deposit = frappe.get_doc("Payment Entry", collect_patient_deposit(patient.name, 50000, "Cash"))
		self.assertEqual(deposit.shifa_cashier_shift, shift)
		self.assertFalse(deposit.shifa_inpatient_record)
		self.assertEqual(flt(deposit.unallocated_amount), 50000)
		# only what the patient paid in advance can be paid back
		self.assertRaises(frappe.ValidationError, refund_payment, patient.name, 60000, company(), "Cash")
		refund = frappe.get_doc("Payment Entry", refund_payment(patient.name, 20000, company(), "Cash"))
		self.assertEqual(refund.payment_type, "Pay")
		from shifa.accounts.clearance import patient_balance

		self.assertEqual(patient_balance(patient.name, company()), -30000)
