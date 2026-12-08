"""Bill an appointment's consultation fee straight from the appointment."""

import frappe
from frappe import _
from frappe.utils import nowdate

from shifa.accounts.payments import ensure_customer


@frappe.whitelist()
def make_fee_invoice(appointment):
	"""A draft invoice holding the appointment's fee, worked out the way Healthcare's "Get Items
	From > Healthcare Services" does (free follow-ups and insurance included). Returns its name."""
	frappe.has_permission("Sales Invoice", "create", throw=True)
	appt = frappe.get_doc("Patient Appointment", appointment)
	appt.check_permission("read")

	draft = frappe.db.get_value(
		"Sales Invoice Item",
		{"reference_dt": "Patient Appointment", "reference_dn": appt.name, "docstatus": 0},
		"parent",
	)
	if draft:
		return draft
	if appt.invoiced:
		frappe.throw(_("This appointment's fee is already billed"))

	from healthcare.healthcare.utils import get_appointments_to_invoice

	patient = frappe.get_doc("Patient", appt.patient)
	line = next(
		(row for row in get_appointments_to_invoice(patient, appt.company) if row["reference_name"] == appt.name),
		None,
	)
	if not line:
		frappe.throw(_("Nothing to bill for this appointment (a free follow-up visit)."))

	invoice = frappe.new_doc("Sales Invoice")
	invoice.patient = appt.patient
	invoice.customer = ensure_customer(appt.patient)
	invoice.company = appt.company
	invoice.due_date = nowdate()
	invoice.set_healthcare_services(
		[
			{
				"dt": line["reference_type"],
				"dn": line["reference_name"],
				"item": line.get("service"),
				"rate": line.get("rate"),
				"income_account": line.get("income_account"),
			}
		]
	)
	invoice.set_missing_values()
	invoice.insert()
	return invoice.name
