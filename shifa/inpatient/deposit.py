"""Admission deposits (سلفة): money taken on admission and settled against the final bill."""

import frappe
from frappe import _
from frappe.utils import flt, nowdate

from erpnext.accounts.doctype.journal_entry.journal_entry import get_default_bank_cash_account
from erpnext.accounts.party import get_party_account


@frappe.whitelist()
def collect_deposit(inpatient_record, amount, mode_of_payment="Cash", reference_no=None):
	frappe.has_permission("Payment Entry", "create", throw=True)
	amount = flt(amount)
	if amount <= 0:
		frappe.throw(_("Deposit amount must be greater than zero"))

	record = frappe.get_doc("Inpatient Record", inpatient_record)
	if record.status in ("Discharged", "Cancelled"):
		frappe.throw(_("Cannot take a deposit for a {0} admission").format(_(record.status)))

	customer = ensure_customer(record.patient)
	company = record.company
	cash_account = _cash_account(mode_of_payment, company)

	pe = frappe.new_doc("Payment Entry")
	pe.payment_type = "Receive"
	pe.company = company
	pe.posting_date = nowdate()
	pe.mode_of_payment = mode_of_payment
	pe.party_type = "Customer"
	pe.party = customer
	pe.paid_from = get_party_account("Customer", customer, company)
	pe.paid_to = cash_account
	pe.paid_amount = amount
	pe.received_amount = amount
	pe.reference_no = reference_no or record.name
	pe.reference_date = nowdate()
	pe.shifa_inpatient_record = record.name
	pe.remarks = _("Admission deposit for {0} ({1})").format(record.patient_name, record.name)
	pe.setup_party_account_field()
	pe.set_missing_values()
	company_currency = frappe.get_cached_value("Company", company, "default_currency")
	for account_field, rate_field in (("paid_from", "source_exchange_rate"), ("paid_to", "target_exchange_rate")):
		if not pe.get(rate_field):
			currency = frappe.get_cached_value("Account", pe.get(account_field), "account_currency")
			if currency and currency != company_currency:
				frappe.throw(_("Deposits are taken in the company currency; account {0} is in {1}").format(pe.get(account_field), currency))
			pe.set(rate_field, 1)
	pe.set_amounts()
	pe.insert()
	pe.submit()
	return pe.name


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


def _cash_account(mode_of_payment, company):
	account = frappe.db.get_value(
		"Mode of Payment Account", {"parent": mode_of_payment, "company": company}, "default_account"
	)
	if account:
		return account
	account = (get_default_bank_cash_account(company, "Cash") or {}).get("account")
	if not account:
		frappe.throw(_("Set a default cash account for {0} in Mode of Payment {1}").format(company, mode_of_payment))
	return account
