"""Admission deposits (سلفة): money taken on admission and settled against the final bill."""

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
