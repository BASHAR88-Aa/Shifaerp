"""Dispense a medication request from its own form. The pharmacist used to see only a "Status"
menu there, and had to open a new invoice and find the patient's prescription to sell it."""

import frappe
from frappe import _
from frappe.utils import flt, nowdate

from shifa.accounts.payments import ensure_customer

MEDICATION_ACTIVE = "active-Medication Request Status"


def quantity_to_dispense(request):
	"""What is left to dispense, counting the repeats the doctor allowed."""
	from healthcare.healthcare.utils import get_billable_drug_qty

	return flt(get_billable_drug_qty(request))


def open_invoice(request_name):
	"""A draft invoice already made for this request, so a second click does not make another."""
	return frappe.db.get_value(
		"Sales Invoice Item",
		{"reference_dt": "Medication Request", "reference_dn": request_name, "docstatus": 0},
		"parent",
	)


@frappe.whitelist()
def make_dispense_invoice(medication_request: str) -> dict:
	"""A draft sales invoice for the medicine left to dispense on this request. Submitting it takes
	the medicine off the pharmacy shelf and marks the request completed."""
	frappe.has_permission("Medication Request", "read", medication_request, throw=True)
	frappe.has_permission("Sales Invoice", "create", throw=True)
	request = frappe.get_doc("Medication Request", medication_request)

	if request.docstatus != 1:
		frappe.throw(_("Submit the medication request before dispensing it"))
	if request.status != MEDICATION_ACTIVE:
		frappe.throw(_("Only an active medication request can be dispensed"))
	if not request.medication_item:
		frappe.throw(_("Set the medicine item (Medication Item) on the request before dispensing it"))

	draft = open_invoice(request.name)
	if draft:
		return {"invoice": draft}

	qty = quantity_to_dispense(request)
	if qty <= 0:
		frappe.throw(_("This medication request is already fully dispensed"))

	description = ""
	if request.dosage and request.period:
		description = _("{0} for {1}").format(request.dosage, request.period)

	invoice = frappe.new_doc("Sales Invoice")
	invoice.company = request.company
	invoice.patient = request.patient
	invoice.customer = ensure_customer(request.patient)
	invoice.posting_date = nowdate()
	invoice.due_date = nowdate()
	# currency, price list and receivable account, as a new invoice opened on screen gets them
	invoice.set_missing_values()
	invoice.set_healthcare_services(
		[
			{
				"item": request.medication_item,
				"dt": "Medication Request",
				"dn": request.name,
				"qty": qty,
				"description": description,
			}
		]
	)
	invoice.insert()
	return {"invoice": invoice.name}
