"""The patient's visit on one screen: everything that happened to them on a day, in order, with
what it cost, what they paid and what they still owe, and one button to bill what is left.

A clinic visit used to be spread over an appointment, an encounter, lab tests, scans, medicine
requests and up to three invoices; reception and the cashier had to open each one."""

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

from shifa.accounts.patient_requests import get_unbilled_requests


def _day(date):
	day = str(getdate(date or nowdate()))
	return [day + " 00:00:00", day + " 23:59:59.999999"]


def _get(doctype, filters, fields, order_by="creation asc"):
	"""What the user may see of the doctype, or nothing."""
	if not frappe.has_permission(doctype, "read"):
		return []
	return frappe.get_list(doctype, filters=filters, fields=fields, order_by=order_by)


def _event(row, kind, title, detail="", status="", amount=None):
	return {
		"time": str(row.creation),
		"kind": kind,
		"title": title,
		"detail": detail or "",
		"status": _(status) if status else "",
		"amount": amount,
		"doctype": row.doctype,
		"name": row.name,
	}


@frappe.whitelist()
def get_visit(patient: str, date: str | None = None) -> dict:
	frappe.has_permission("Patient", "read", patient, throw=True)
	start, end = _day(date)
	created = [["creation", ">=", start], ["creation", "<=", end]]
	day = getdate(start[:10])
	p = frappe.db.get_value(
		"Patient", patient, ["patient_name", "shifa_file_number", "sex", "dob", "mobile", "customer"], as_dict=True
	)
	events = []

	def add(doctype, fields, make, extra=None):
		for row in _get(doctype, [["patient", "=", patient], *created, *(extra or [])], ["name", "creation", *fields]):
			row.doctype = doctype
			events.append(make(row))

	add(
		"Patient Appointment",
		["practitioner_name", "appointment_type", "status", "position_in_queue"],
		lambda r: _event(
			r,
			"appointment",
			_("Appointment with {0}").format(r.practitioner_name or ""),
			" · ".join(filter(None, [_(r.appointment_type or ""), _("Queue No. {0}").format(r.position_in_queue) if r.position_in_queue else ""])),
			r.status,
		),
	)
	add(
		"Emergency Record",
		["chief_complaint", "status"],
		lambda r: _event(r, "emergency", _("Emergency"), r.chief_complaint, r.status),
	)
	add(
		"Inpatient Record",
		["status", "admission_service_unit_type"],
		lambda r: _event(r, "admission", _("Admission"), _(r.admission_service_unit_type or ""), r.status),
	)
	add(
		"Patient Encounter",
		["practitioner_name", "docstatus", "encounter_comment"],
		lambda r: _event(
			r,
			"encounter",
			_("Seen by {0}").format(r.practitioner_name or ""),
			frappe.utils.strip_html(r.encounter_comment or "")[:140],
			"Completed" if r.docstatus == 1 else "With the doctor",
		),
		[["docstatus", "<", 2]],
	)
	add(
		"Service Request",
		["template_dt", "template_dn", "billing_status", "status"],
		lambda r: _event(r, "order", _("Ordered: {0}").format(r.template_dn), _(r.template_dt or ""), r.billing_status),
		[["docstatus", "=", 1]],
	)
	add(
		"Medication Request",
		["medication", "medication_item", "quantity", "billing_status"],
		lambda r: _event(r, "medicine", _("Medicine: {0}").format(r.medication or r.medication_item), f"× {flt(r.quantity):g}", r.billing_status),
		[["docstatus", "=", 1]],
	)
	add(
		"Lab Test",
		["lab_test_name", "status"],
		lambda r: _event(r, "result", _("Lab test: {0}").format(r.lab_test_name), "", r.status),
		[["docstatus", "<", 2]],
	)
	add(
		"Observation",
		["observation_template", "status"],
		lambda r: _event(r, "result", _("Imaging: {0}").format(r.observation_template), "", r.status),
		[["docstatus", "<", 2], ["parent_observation", "is", "not set"]],
	)

	billed = 0
	for row in _get(
		"Sales Invoice",
		[["patient", "=", patient], ["posting_date", "=", day], ["docstatus", "=", 1]],
		["name", "creation", "grand_total", "outstanding_amount", "status", "currency"],
	):
		row.doctype = "Sales Invoice"
		billed += flt(row.grand_total)
		events.append(_event(row, "invoice", _("Invoice {0}").format(row.name), "", row.status, flt(row.grand_total)))

	paid = 0
	if p.customer:
		for row in _get(
			"Payment Entry",
			[["party_type", "=", "Customer"], ["party", "=", p.customer], ["posting_date", "=", day], ["docstatus", "=", 1], ["payment_type", "=", "Receive"]],
			["name", "creation", "base_received_amount", "paid_amount", "mode_of_payment"],
		):
			row.doctype = "Payment Entry"
			amount = flt(row.base_received_amount) or flt(row.paid_amount)
			paid += amount
			events.append(_event(row, "payment", _("Paid"), _(row.mode_of_payment or ""), "", amount))

	events.sort(key=lambda e: e["time"])

	owed = 0
	if frappe.has_permission("Sales Invoice", "read"):
		owed = flt(
			frappe.db.sql(
				"select sum(outstanding_amount) from `tabSales Invoice` where patient=%s and docstatus=1",
				patient,
			)[0][0]
		)

	unbilled = []
	company = frappe.defaults.get_user_default("Company") or frappe.db.get_value("Company", {}, "name")
	if frappe.has_permission("Sales Invoice", "create"):
		unbilled = [
			{"label": r["label"], "qty": r.get("qty") or 1, "type": _(r["dt"])}
			for r in get_unbilled_requests(patient, company, p.customer)
		]

	return {
		"patient": {
			"name": patient,
			"patient_name": p.patient_name,
			"file_number": p.shifa_file_number,
			"sex": _(p.sex) if p.sex else "",
			"age": frappe.utils.date_diff(nowdate(), p.dob) // 365 if p.dob else None,
			"mobile": p.mobile,
		},
		"date": str(day),
		"events": events,
		"billed": billed,
		"paid": paid,
		"owed": owed,
		"unbilled": unbilled,
		"can_bill": frappe.has_permission("Sales Invoice", "create"),
	}


@frappe.whitelist()
def bill_visit(patient: str) -> str:
	"""A draft invoice with everything the patient still owes, for the cashier to submit and
	collect at once. Returns its name."""
	frappe.has_permission("Sales Invoice", "create", throw=True)
	company = frappe.defaults.get_user_default("Company") or frappe.db.get_value("Company", {}, "name")
	customer = frappe.db.get_value("Patient", patient, "customer")
	rows = get_unbilled_requests(patient, company, customer)
	if not rows:
		frappe.throw(_("This patient has no requests left to bill"))
	invoice = frappe.new_doc("Sales Invoice")
	invoice.update(
		{
			"patient": patient,
			"customer": customer,
			"company": company,
			# Healthcare prices each line from this list, or from any selling list when it is empty
			"selling_price_list": frappe.db.get_single_value("Selling Settings", "selling_price_list") or "Standard Selling",
		}
	)
	invoice.set_healthcare_services(rows)
	invoice.set_missing_values()
	invoice.insert()
	return invoice.name
