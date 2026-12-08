import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt, nowdate

from shifa.accounts.payments import receive_payment
from shifa.setup.outpatient import CONSULTATION_ITEM, setup_outpatient
from shifa.setup.usd_cash import USD_MODE_OF_PAYMENT, setup_usd_cash
from shifa.shifa.doctype.doctor_share_rule.doctor_share_rule import compute_share, get_rules, match_rule
from shifa.shifa.doctype.shifa_settings.shifa_settings import set_daily_exchange_rate
from shifa.shifa.report.doctor_shares.doctor_shares import execute as doctor_shares

RATE = 1500


def company():
	return frappe.db.get_value("Company", {}, "name")


def make_patient():
	return frappe.get_doc(
		{"doctype": "Patient", "first_name": f"مراجع {frappe.generate_hash(length=4)}", "sex": "Female"}
	).insert(ignore_permissions=True)


def make_practitioner():
	return frappe.get_doc(
		{"doctype": "Healthcare Practitioner", "first_name": f"د. {frappe.generate_hash(length=4)}"}
	).insert(ignore_permissions=True)


def make_invoice(patient, practitioner, amount, is_return=False, return_against=None):
	from shifa.accounts.payments import ensure_customer

	invoice = frappe.get_doc(
		{
			"doctype": "Sales Invoice",
			"company": company(),
			"customer": ensure_customer(patient.name),
			"patient": patient.name,
			"posting_date": nowdate(),
			"due_date": nowdate(),
			"is_return": 1 if is_return else 0,
			"return_against": return_against,
			"items": [
				{"item_code": CONSULTATION_ITEM, "qty": -1 if is_return else 1, "rate": amount, "practitioner": practitioner.name}
			],
		}
	)
	invoice.insert(ignore_permissions=True)
	invoice.submit()
	return invoice


class TestDollarPayments(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_outpatient()
		setup_usd_cash()

	def test_usd_cash_box_created(self):
		account = frappe.db.get_value(
			"Mode of Payment Account", {"parent": USD_MODE_OF_PAYMENT, "company": company()}, "default_account"
		)
		self.assertEqual(frappe.db.get_value("Account", account, "account_currency"), "USD")

	def test_dollars_reduce_dinar_balance_at_todays_rate(self):
		set_daily_exchange_rate("USD", "IQD", RATE)
		patient = make_patient()
		pe = frappe.get_doc("Payment Entry", receive_payment(patient.name, 100, company(), USD_MODE_OF_PAYMENT))
		self.assertEqual(flt(pe.received_amount), 100)
		self.assertEqual(flt(pe.paid_amount), 100 * RATE)
		self.assertEqual(flt(pe.target_exchange_rate), RATE)
		self.assertEqual(pe.docstatus, 1)

	def test_dollar_payment_settles_invoice(self):
		set_daily_exchange_rate("USD", "IQD", RATE)
		patient = make_patient()
		invoice = make_invoice(patient, make_practitioner(), 30000)
		receive_payment(patient.name, 20, company(), USD_MODE_OF_PAYMENT, sales_invoice=invoice.name)
		self.assertEqual(flt(frappe.db.get_value("Sales Invoice", invoice.name, "outstanding_amount")), 0)

	def test_dinar_figure_in_dollar_box_refused(self):
		# 7,800 typed as dollars would be 11.7 million dinars on a 30,000 bill
		set_daily_exchange_rate("USD", "IQD", RATE)
		patient = make_patient()
		invoice = make_invoice(patient, make_practitioner(), 30000)
		self.assertRaises(
			frappe.ValidationError,
			receive_payment,
			patient.name,
			7800,
			company(),
			USD_MODE_OF_PAYMENT,
			sales_invoice=invoice.name,
		)
		self.assertEqual(flt(frappe.db.get_value("Sales Invoice", invoice.name, "outstanding_amount")), 30000)

	def test_extra_kept_as_advance_when_asked(self):
		set_daily_exchange_rate("USD", "IQD", RATE)
		patient = make_patient()
		invoice = make_invoice(patient, make_practitioner(), 30000)
		pe = frappe.get_doc(
			"Payment Entry",
			receive_payment(
				patient.name, 30, company(), USD_MODE_OF_PAYMENT, sales_invoice=invoice.name, allow_advance=1
			),
		)
		self.assertEqual(flt(pe.paid_amount), 30 * RATE)
		self.assertEqual(flt(pe.unallocated_amount), 30 * RATE - 30000)

	def test_payment_currency_for_dialog(self):
		set_daily_exchange_rate("USD", "IQD", RATE)
		from shifa.accounts.payments import payment_currency

		self.assertEqual(payment_currency(USD_MODE_OF_PAYMENT, company())["rate"], RATE)
		self.assertEqual(payment_currency("Cash", company())["rate"], 1)

	def test_stale_rate_refused(self):
		frappe.db.delete("Currency Exchange", {"from_currency": "USD", "to_currency": "IQD"})
		set_daily_exchange_rate("USD", "IQD", RATE, date=add_days(nowdate(), -10))
		patient = make_patient()
		self.assertRaises(frappe.ValidationError, receive_payment, patient.name, 10, company(), USD_MODE_OF_PAYMENT)

	def test_dinar_payment_unchanged(self):
		patient = make_patient()
		pe = frappe.get_doc("Payment Entry", receive_payment(patient.name, 25000, company(), "Cash"))
		self.assertEqual(flt(pe.paid_amount), 25000)
		self.assertEqual(flt(pe.received_amount), 25000)


class TestDoctorShares(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_outpatient()

	def rule(self, practitioner, share_type, value, applies_to="All Services", **extra):
		return frappe.get_doc(
			{
				"doctype": "Doctor Share Rule",
				"practitioner": practitioner.name,
				"applies_to": applies_to,
				"share_type": share_type,
				"share_value": value,
				**extra,
			}
		).insert(ignore_permissions=True)

	def test_most_specific_rule_wins(self):
		doctor = make_practitioner()
		self.rule(doctor, "Percentage", 40)
		self.rule(doctor, "Fixed Amount", 5000, "Item", item=CONSULTATION_ITEM)
		rules = get_rules([doctor.name])
		self.assertEqual(match_rule(rules, doctor.name, CONSULTATION_ITEM, "Services").share_type, "Fixed Amount")
		self.assertEqual(match_rule(rules, doctor.name, "other", "Services").share_value, 40)
		self.assertEqual(compute_share(match_rule(rules, doctor.name, "other", "Services"), 30000, 1), 12000)

	def test_percentage_over_100_rejected(self):
		self.assertRaises(frappe.ValidationError, self.rule, make_practitioner(), "Percentage", 120)

	def test_report_totals_and_returns(self):
		doctor = make_practitioner()
		self.rule(doctor, "Percentage", 50)
		patient = make_patient()
		first = make_invoice(patient, doctor, 30000)
		make_invoice(patient, doctor, 20000)
		make_invoice(patient, doctor, 30000, is_return=True, return_against=first.name)

		_cols, rows, _m, _c, summary = doctor_shares(
			{"practitioner": doctor.name, "from_date": nowdate(), "to_date": nowdate(), "group_by_practitioner": 1}
		)
		self.assertEqual(len(rows), 1)
		self.assertEqual(flt(rows[0].net_amount), 20000)
		self.assertEqual(flt(rows[0].share), 10000)
		self.assertEqual(flt(rows[0].hospital_share), 10000)
		self.assertEqual(rows[0].services, 1)
