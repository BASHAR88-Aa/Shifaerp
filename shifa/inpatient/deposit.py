"""Deposits (سلفة): money taken in advance and settled against the patient's bills.

An admission deposit is linked to the admission and shows on its Inpatient Statement. A clinic
patient's deposit (before an operation is booked, or for a course of treatment) is the same
payment without an admission: it stays on the patient's account as an advance, and the patient's
next invoices use it automatically (shifa.overrides.sales_invoice.use_patient_deposits)."""

import frappe
from frappe import _

from shifa.accounts.payments import ensure_customer, receive_payment  # noqa: F401  (ensure_customer re-exported)


@frappe.whitelist()
def collect_deposit(inpatient_record, amount, mode_of_payment="Cash", reference_no=None):
	"""`amount` is in the mode of payment's currency: dollars for the dollar cash box."""
	record = frappe.get_doc("Inpatient Record", inpatient_record)
	if record.status in ("Discharged", "Cancelled"):
		frappe.throw(_("Cannot take a deposit for a {0} admission").format(_(record.status)))
	return receive_payment(
		patient=record.patient,
		amount=amount,
		company=record.company,
		mode_of_payment=mode_of_payment,
		inpatient_record=record.name,
		reference_no=reference_no,
		remarks=_("Admission deposit for {0} ({1})").format(record.patient_name, record.name),
	)


@frappe.whitelist()
def collect_patient_deposit(patient, amount, mode_of_payment="Cash", reference_no=None, company=None):
	"""A deposit not tied to an admission. `amount` is in the mode of payment's currency."""
	patient_name = frappe.db.get_value("Patient", patient, "patient_name")
	if not patient_name:
		frappe.throw(_("Patient {0} not found").format(patient))
	company = company or frappe.defaults.get_user_default("Company") or frappe.db.get_value("Company", {}, "name")
	return receive_payment(
		patient=patient,
		amount=amount,
		company=company,
		mode_of_payment=mode_of_payment,
		reference_no=reference_no,
		remarks=_("Deposit for {0}").format(patient_name),
	)
