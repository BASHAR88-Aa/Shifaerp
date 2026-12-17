"""Running account for one admission: bed days, ICU ventilator days, invoices and deposits, and
what is still due.

Balance due = bed and ventilator days not yet invoiced + unpaid invoices - deposits not yet set
against an invoice.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from shifa.inpatient.bed_days import bed_days


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.get("inpatient_record"):
		return get_columns(), [], None, None, []
	record = frappe.get_doc("Inpatient Record", filters.inpatient_record)
	beds = bed_rows(record)
	ventilator = ventilator_rows(record)
	invoices = invoice_rows(record)
	deposits = deposit_rows(record)
	return (
		get_columns(),
		beds + ventilator + invoices + deposits,
		patient_header(record),
		None,
		get_summary(beds, invoices, deposits, ventilator),
	)


def patient_header(record):
	"""Who the statement is for, above the table and on the printed copy given to the family."""
	file_number = frappe.db.get_value("Patient", record.patient, "shifa_file_number") if frappe.get_meta(
		"Patient"
	).has_field("shifa_file_number") else None
	current_bed = next(
		(occ.service_unit for occ in reversed(record.inpatient_occupancies) if occ.service_unit and not occ.left),
		None,
	)
	parts = [
		(_("Patient"), record.patient_name),
		(_("File Number"), file_number or record.patient),
		(_("Admitted"), frappe.format(record.admitted_datetime, {"fieldtype": "Datetime"}) if record.admitted_datetime else ""),
		(_("Discharged"), frappe.format(record.discharge_datetime, {"fieldtype": "Datetime"}) if record.get("discharge_datetime") else ""),
		(_("Bed"), current_bed or ""),
		(_("Doctor"), frappe.db.get_value("Healthcare Practitioner", record.primary_practitioner, "practitioner_name") if record.primary_practitioner else ""),
		(_("Status"), _(record.status)),
	]
	cells = "".join(
		f'<span style="margin-inline-end:24px;white-space:nowrap"><b>{frappe.utils.escape_html(label)}:</b> '
		f'<span dir="auto">{frappe.utils.escape_html(str(value))}</span></span>'
		for label, value in parts
		if value
	)
	return f'<div class="shifa-statement-header" style="font-size:14px;line-height:2">{cells}</div>'


def get_columns():
	return [
		{"fieldname": "section", "label": _("Type"), "fieldtype": "Data", "width": 110},
		{"fieldname": "description", "label": _("Description"), "fieldtype": "Data", "width": 230},
		{"fieldname": "reference", "label": _("Reference"), "fieldtype": "Dynamic Link", "options": "reference_doctype", "width": 170},
		{"fieldname": "reference_doctype", "label": _("Reference Type"), "fieldtype": "Data", "hidden": 1},
		{"fieldname": "date", "label": _("Date"), "fieldtype": "Date", "width": 100},
		{"fieldname": "qty", "label": _("Days"), "fieldtype": "Float", "precision": 0, "width": 70},
		{"fieldname": "rate", "label": _("Rate"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "amount", "label": _("Amount"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "outstanding", "label": _("Outstanding"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 110},
	]


def billable_days(check_in, check_out=None):
	"""Days in bed by the hospital's rule in Shifa Settings, the same rule the invoice uses."""
	return bed_days(check_in, check_out)


def bed_rate(service_unit):
	unit_type = frappe.db.get_value("Healthcare Service Unit", service_unit, "service_unit_type")
	if not unit_type:
		return 0, None
	item, type_rate, billable = frappe.db.get_value(
		"Healthcare Service Unit Type", unit_type, ["item", "rate", "is_billable"]
	)
	if not billable:
		return 0, item
	price_list = frappe.db.get_single_value("Selling Settings", "selling_price_list")
	price = frappe.db.get_value(
		"Item Price", {"item_code": item, "price_list": price_list, "selling": 1}, "price_list_rate"
	) if price_list else None
	return flt(price if price is not None else type_rate), item


def bed_rows(record):
	rows = []
	for occ in record.inpatient_occupancies:
		if not occ.check_in:
			continue
		days = billable_days(occ.check_in, occ.check_out if occ.left else None)
		rate, _item = bed_rate(occ.service_unit)
		# A bed still occupied can be invoiced up to today; only the days after that are owed.
		billed = 0 if occ.invoiced else invoiced_days(occ.name)
		owed = max(flt(days) - billed, 0)
		rows.append(
			frappe._dict(
				section=_("Bed"),
				description=occ.service_unit,
				reference_doctype="Healthcare Service Unit",
				reference=occ.service_unit,
				date=getdate(occ.check_in),
				qty=days,
				rate=rate,
				amount=days * rate,
				outstanding=0 if occ.invoiced else owed * rate,
				status=_("Invoiced")
				if occ.invoiced or (billed and not owed)
				else (_("Current") if not occ.left else _("Not Invoiced")),
				invoiced=occ.invoiced,
			)
		)
	return rows


def ventilator_rows(record):
	"""Days on the ventilator (ICU Flowsheet), billed per day with the Ventilator Day item."""
	from shifa.inpatient.icu import ventilator_item
	from shifa.surgery.charges import selling_rate

	item = ventilator_item()
	days = frappe.get_all(
		"ICU Ventilator Day",
		filters={"inpatient_record": record.name},
		fields=["ventilation_date", "invoiced"],
		order_by="ventilation_date asc",
	)
	if not item or not days:
		return []
	rate = selling_rate(item)
	billed = sum(1 for d in days if d.invoiced)
	owed = len(days) - billed
	return [
		frappe._dict(
			section=_("Ventilator"),
			description=frappe.db.get_value("Item", item, "item_name") or item,
			reference_doctype="Item",
			reference=item,
			date=days[0].ventilation_date,
			qty=len(days),
			rate=rate,
			amount=len(days) * rate,
			outstanding=owed * rate,
			status=_("Invoiced") if not owed else (_("Not Invoiced") if not billed else _("Partly Invoiced")),
		)
	]


def invoiced_days(occupancy):
	"""Bed days already on submitted invoices for this occupancy."""
	rows = frappe.get_all(
		"Sales Invoice Item",
		filters={"reference_dt": "Inpatient Occupancy", "reference_dn": occupancy, "docstatus": 1},
		pluck="qty",
	)
	return sum(flt(q) for q in rows)


def invoice_rows(record):
	since = getdate(record.admitted_datetime or record.scheduled_date or record.creation)
	invoices = frappe.get_all(
		"Sales Invoice",
		filters={"patient": record.patient, "company": record.company, "docstatus": 1, "posting_date": (">=", since)},
		fields=["name", "posting_date", "grand_total", "outstanding_amount", "status", "is_return"],
		order_by="posting_date asc",
	)
	return [
		frappe._dict(
			section=_("Invoice"),
			description=_("Credit Note") if inv.is_return else _("Sales Invoice"),
			reference_doctype="Sales Invoice",
			reference=inv.name,
			date=inv.posting_date,
			amount=flt(inv.grand_total),
			outstanding=flt(inv.outstanding_amount),
			status=_(inv.status),
		)
		for inv in invoices
	]


def deposit_rows(record):
	deposits = frappe.get_all(
		"Payment Entry",
		filters={"shifa_inpatient_record": record.name, "docstatus": 1},
		fields=["name", "posting_date", "paid_amount", "unallocated_amount", "mode_of_payment"],
		order_by="posting_date asc",
	)
	return [
		frappe._dict(
			section=_("Deposit"),
			description=_(pe.mode_of_payment) if pe.mode_of_payment else _("Deposit"),
			reference_doctype="Payment Entry",
			reference=pe.name,
			date=pe.posting_date,
			amount=-flt(pe.paid_amount),
			outstanding=-flt(pe.unallocated_amount),
			status=_("Unallocated") if flt(pe.unallocated_amount) else _("Settled"),
		)
		for pe in deposits
	]


def get_summary(beds, invoices, deposits, ventilator=()):
	unbilled_beds = sum(r.outstanding for r in beds)
	unbilled_ventilator = sum(r.outstanding for r in ventilator)
	invoiced = sum(r.amount for r in invoices)
	unpaid_invoices = sum(r.outstanding for r in invoices)
	free_deposits = -sum(r.outstanding for r in deposits)
	balance = unbilled_beds + unbilled_ventilator + unpaid_invoices - free_deposits
	ventilator_summary = (
		[{"label": _("Ventilator Days Not Invoiced"), "value": unbilled_ventilator, "datatype": "Currency"}]
		if unbilled_ventilator
		else []
	)
	return [
		{"label": _("Bed Days Not Invoiced"), "value": unbilled_beds, "datatype": "Currency"},
		*ventilator_summary,
		{"label": _("Invoiced"), "value": invoiced, "datatype": "Currency"},
		{"label": _("Deposits Received"), "value": -sum(r.amount for r in deposits), "datatype": "Currency"},
		{
			"label": _("Balance Due") if balance >= 0 else _("Refund Due"),
			"value": abs(balance),
			"datatype": "Currency",
			"indicator": "Red" if balance > 0 else "Green",
		},
	]
