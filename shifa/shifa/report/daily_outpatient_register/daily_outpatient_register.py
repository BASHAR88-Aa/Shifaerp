"""One row per outpatient appointment for a day, with the reception cash summary on top."""

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.date = getdate(filters.get("date") or nowdate())
	rows = get_data(filters)
	return get_columns(), rows, None, None, get_summary(rows)


def get_columns():
	return [
		{"fieldname": "appointment_time", "label": _("Time"), "fieldtype": "Time", "width": 80},
		{"fieldname": "position_in_queue", "label": _("Queue No."), "fieldtype": "Int", "width": 80},
		{
			"fieldname": "appointment",
			"label": _("Appointment"),
			"fieldtype": "Link",
			"options": "Patient Appointment",
			"width": 150,
		},
		{"fieldname": "patient", "label": _("Patient"), "fieldtype": "Link", "options": "Patient", "width": 130},
		{"fieldname": "patient_name", "label": _("Patient Name"), "fieldtype": "Data", "width": 180},
		{"fieldname": "practitioner_name", "label": _("Practitioner"), "fieldtype": "Data", "width": 160},
		{
			"fieldname": "department",
			"label": _("Medical Department"),
			"fieldtype": "Link",
			"options": "Medical Department",
			"width": 140,
		},
		{
			"fieldname": "appointment_type",
			"label": _("Appointment Type"),
			"fieldtype": "Link",
			"options": "Appointment Type",
			"width": 110,
		},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 100},
		{
			"fieldname": "mode_of_payment",
			"label": _("Mode of Payment"),
			"fieldtype": "Link",
			"options": "Mode of Payment",
			"width": 120,
		},
		{"fieldname": "paid_amount", "label": _("Paid Amount"), "fieldtype": "Currency", "width": 120},
		{
			"fieldname": "ref_sales_invoice",
			"label": _("Invoice"),
			"fieldtype": "Link",
			"options": "Sales Invoice",
			"width": 150,
		},
	]


def get_data(filters):
	conditions = {"appointment_date": filters.date, "status": ("!=", "Cancelled")}
	for field in ("practitioner", "department", "company"):
		if filters.get(field):
			conditions[field] = filters.get(field)

	rows = frappe.get_all(
		"Patient Appointment",
		filters=conditions,
		fields=[
			"appointment_time",
			"position_in_queue",
			"name as appointment",
			"patient",
			"patient_name",
			"practitioner_name",
			"department",
			"appointment_type",
			"status",
			"mode_of_payment",
			"paid_amount",
			"ref_sales_invoice",
		],
		order_by="appointment_time asc, position_in_queue asc",
	)
	for row in rows:
		# Healthcare numbers the queue when the patient arrives; until then the number is blank, not 0.
		row.position_in_queue = row.position_in_queue or None
	add_invoice_payments(rows)
	return rows


def add_invoice_payments(rows):
	"""Healthcare fills the appointment's paid amount only when the fee is taken in its booking
	popup. A fee billed on an invoice (Get Items From, or "Bill Consultation Fee") is found
	through the invoice line that points at the appointment, and counts as much as was paid."""
	pending = [r.appointment for r in rows if not flt(r.paid_amount)]
	if not pending:
		return
	lines = frappe.db.sql(
		"""
		select item.reference_dn as appointment, inv.name as invoice, item.base_net_amount as amount,
			inv.base_grand_total as grand_total, inv.outstanding_amount as outstanding
		from `tabSales Invoice Item` item
		join `tabSales Invoice` inv on inv.name = item.parent
		where item.reference_dt = 'Patient Appointment' and item.reference_dn in %(appointments)s
			and inv.docstatus = 1 and inv.is_return = 0
		""",
		{"appointments": pending},
		as_dict=True,
	)
	invoices = {line.invoice for line in lines}
	modes = {}
	if invoices:
		for ref in frappe.db.sql(
			"""
			select ref.reference_name as invoice, pe.mode_of_payment
			from `tabPayment Entry Reference` ref
			join `tabPayment Entry` pe on pe.name = ref.parent
			where ref.reference_doctype = 'Sales Invoice' and ref.reference_name in %(invoices)s
				and pe.docstatus = 1
			order by pe.posting_date
			""",
			{"invoices": list(invoices)},
			as_dict=True,
		):
			modes.setdefault(ref.invoice, ref.mode_of_payment)
	by_appointment = {line.appointment: line for line in lines}
	for row in rows:
		line = by_appointment.get(row.appointment)
		if not line:
			continue
		paid_share = 1 - flt(line.outstanding) / flt(line.grand_total) if flt(line.grand_total) else 0
		row.paid_amount = flt(line.amount) * max(0, min(1, paid_share))
		row.ref_sales_invoice = row.ref_sales_invoice or line.invoice
		row.mode_of_payment = row.mode_of_payment or modes.get(line.invoice)


def get_summary(rows):
	total_paid = sum(flt(r.paid_amount) for r in rows)
	no_show = sum(1 for r in rows if r.status == "No Show")
	seen = sum(1 for r in rows if r.status in ("Checked In", "Checked Out", "Closed"))
	summary = [
		{"label": _("Appointments"), "value": len(rows), "datatype": "Int"},
		{"label": _("Patients Seen"), "value": seen, "datatype": "Int", "indicator": "Green"},
		{"label": _("No Show"), "value": no_show, "datatype": "Int", "indicator": "Red"},
		{"label": _("Total Collected"), "value": total_paid, "datatype": "Currency", "indicator": "Blue"},
	]

	by_mode = {}
	for r in rows:
		if flt(r.paid_amount):
			mode = r.mode_of_payment or _("Not Set")
			by_mode[mode] = by_mode.get(mode, 0) + flt(r.paid_amount)
	for mode, amount in sorted(by_mode.items()):
		summary.append({"label": mode, "value": amount, "datatype": "Currency"})
	return summary
