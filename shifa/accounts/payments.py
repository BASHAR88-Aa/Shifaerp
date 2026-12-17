"""Take money from a patient in dinars or dollars.

A dollar payment is booked in the dollar cash box at today's rate (Shifa Settings), and the
patient's dinar balance goes down by the dinar value, so the bill stays in dinars.
"""

import frappe
from frappe import _
from frappe.utils import cint, date_diff, flt, nowdate

from erpnext.accounts.doctype.journal_entry.journal_entry import get_default_bank_cash_account
from erpnext.accounts.party import get_party_account


@frappe.whitelist()
def receive_payment(
	patient,
	amount,
	company,
	mode_of_payment="Cash",
	inpatient_record=None,
	sales_invoice=None,
	reference_no=None,
	remarks=None,
	allow_advance=False,
):
	"""`amount` is in the currency of the mode of payment's cash account (dinars or dollars).

	Against an invoice, more than what is left on it is refused unless `allow_advance` says the
	extra is meant to stay on the patient's account as an advance: a dinar figure typed into a
	dollar box would otherwise be taken as millions of dinars."""
	frappe.has_permission("Payment Entry", "create", throw=True)
	amount = flt(amount)
	if amount <= 0:
		frappe.throw(_("Amount must be greater than zero"))

	customer = ensure_customer(patient)
	company_currency = frappe.get_cached_value("Company", company, "default_currency")
	receivable = get_party_account("Customer", customer, company)
	cash_account = cash_account_for(mode_of_payment, company)
	cash_currency = frappe.get_cached_value("Account", cash_account, "account_currency") or company_currency

	rate = 1.0
	if cash_currency != company_currency:
		rate = daily_rate(cash_currency, company_currency)

	pe = frappe.new_doc("Payment Entry")
	pe.payment_type = "Receive"
	pe.company = company
	pe.posting_date = nowdate()
	pe.mode_of_payment = mode_of_payment
	pe.party_type = "Customer"
	pe.party = customer
	pe.paid_from = receivable
	pe.paid_to = cash_account
	pe.paid_from_account_currency = company_currency
	pe.paid_to_account_currency = cash_currency
	pe.received_amount = amount  # what went into the cash box
	pe.paid_amount = flt(amount * rate, pe.precision("paid_amount"))  # what comes off the patient's balance
	pe.source_exchange_rate = 1
	pe.target_exchange_rate = rate
	pe.reference_no = reference_no or inpatient_record or sales_invoice or patient
	pe.reference_date = nowdate()
	pe.shifa_inpatient_record = inpatient_record
	pe.remarks = remarks

	if sales_invoice:
		outstanding = flt(frappe.db.get_value("Sales Invoice", sales_invoice, "outstanding_amount"))
		# a dollar amount rounded to cents can pass the bill by less than one cent's worth
		tolerance = rate * 0.01 if rate != 1 else 0
		if pe.paid_amount > outstanding + tolerance and not cint(allow_advance):
			frappe.throw(
				_("{0} is more than the {1} left on the invoice").format(
					frappe.format_value(pe.paid_amount, {"fieldtype": "Currency", "options": company_currency}),
					frappe.format_value(outstanding, {"fieldtype": "Currency", "options": company_currency}),
				),
				title=_("Amount Too High"),
			)
		pe.append(
			"references",
			{
				"reference_doctype": "Sales Invoice",
				"reference_name": sales_invoice,
				"allocated_amount": min(outstanding, pe.paid_amount),
			},
		)

	pe.setup_party_account_field()
	pe.set_missing_values()
	pe.set_amounts()
	pe.insert()
	pe.submit()
	return pe.name


@frappe.whitelist()
def refund_payment(patient, amount, company, mode_of_payment="Cash", reference_no=None, remarks=None):
	"""Pay back what the patient paid in advance (a deposit left over after the final bill), from
	the cash box of the mode of payment: `amount` is in that box's currency. More than the
	patient's advance is refused."""
	frappe.has_permission("Payment Entry", "create", throw=True)
	from shifa.accounts.clearance import patient_balance

	amount = flt(amount)
	if amount <= 0:
		frappe.throw(_("Amount must be greater than zero"))
	customer = ensure_customer(patient)
	company_currency = frappe.get_cached_value("Company", company, "default_currency")
	receivable = get_party_account("Customer", customer, company)
	cash_account = cash_account_for(mode_of_payment, company)
	cash_currency = frappe.get_cached_value("Account", cash_account, "account_currency") or company_currency
	rate = 1.0 if cash_currency == company_currency else daily_rate(cash_currency, company_currency)

	pe = frappe.new_doc("Payment Entry")
	pe.payment_type = "Pay"
	pe.company = company
	pe.posting_date = nowdate()
	pe.mode_of_payment = mode_of_payment
	pe.party_type = "Customer"
	pe.party = customer
	pe.paid_from = cash_account
	pe.paid_to = receivable
	pe.paid_from_account_currency = cash_currency
	pe.paid_to_account_currency = company_currency
	pe.paid_amount = amount  # what left the cash box
	pe.received_amount = flt(amount * rate, pe.precision("received_amount"))  # what goes back on the patient's balance
	pe.source_exchange_rate = rate
	pe.target_exchange_rate = 1
	advance = -patient_balance(patient, company)
	tolerance = rate * 0.01 if rate != 1 else 0
	if pe.received_amount > advance + tolerance:
		frappe.throw(
			_("The patient has only {0} paid in advance").format(
				frappe.format_value(max(advance, 0), {"fieldtype": "Currency", "options": company_currency})
			),
			title=_("Amount Too High"),
		)
	pe.reference_no = reference_no or patient
	pe.reference_date = nowdate()
	pe.remarks = remarks or _("Refund to {0}").format(frappe.db.get_value("Patient", patient, "patient_name"))
	pe.setup_party_account_field()
	pe.set_missing_values()
	pe.set_amounts()
	pe.insert()
	pe.submit()
	return pe.name


@frappe.whitelist()
def payment_currency(mode_of_payment, company):
	"""The cash box currency of a mode of payment and today's rate to dinars, for the payment dialog."""
	frappe.has_permission("Payment Entry", "create", throw=True)
	company_currency = frappe.get_cached_value("Company", company, "default_currency")
	cash_account = cash_account_for(mode_of_payment, company)
	currency = frappe.get_cached_value("Account", cash_account, "account_currency") or company_currency
	rate = 1.0 if currency == company_currency else daily_rate(currency, company_currency)
	return {"currency": currency, "company_currency": company_currency, "rate": rate}


MAX_RATE_AGE_DAYS = 3


def daily_rate(from_currency, to_currency):
	"""The hospital's own rate from Shifa Settings, never an online feed: the Iraqi market rate
	differs from the official one. Refuses a rate older than a few days."""
	row = frappe.db.get_value(
		"Currency Exchange",
		{"from_currency": from_currency, "to_currency": to_currency, "date": ("<=", nowdate())},
		["exchange_rate", "date"],
		order_by="date desc",
		as_dict=True,
	)
	if not row or date_diff(nowdate(), row.date) > MAX_RATE_AGE_DAYS:
		frappe.throw(
			_("Enter today's {0} exchange rate in Shifa Settings first").format(from_currency),
			title=_("No Exchange Rate"),
		)
	return flt(row.exchange_rate)


def ensure_customer(patient):
	customer = frappe.db.get_value("Patient", patient, "customer")
	if customer:
		return customer
	patient_doc = frappe.get_doc("Patient", patient)
	customer = frappe.get_doc(
		{
			"doctype": "Customer",
			"customer_name": patient_doc.patient_name,
			"customer_type": "Individual",
			"customer_group": frappe.db.get_single_value("Selling Settings", "customer_group")
			or frappe.db.get_value("Customer Group", {"is_group": 0}, "name"),
			"territory": frappe.db.get_single_value("Selling Settings", "territory")
			or frappe.db.get_value("Territory", {"is_group": 0}, "name"),
		}
	).insert(ignore_permissions=True)
	frappe.db.set_value("Patient", patient, "customer", customer.name)
	return customer.name


def cash_account_for(mode_of_payment, company):
	account = frappe.db.get_value(
		"Mode of Payment Account", {"parent": mode_of_payment, "company": company}, "default_account"
	)
	if account:
		return account
	account = (get_default_bank_cash_account(company, "Cash") or {}).get("account")
	if not account:
		frappe.throw(_("Set a default cash account for {0} in Mode of Payment {1}").format(company, mode_of_payment))
	return account
