"""Running account for one admission: bed days, invoices and deposits, and what is still due.

Balance due = bed days not yet invoiced + unpaid invoices - deposits not yet set against an invoice.
"""

import math

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime, getdate, now_datetime, time_diff_in_hours


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.get("inpatient_record"):
		return get_columns(), [], None, None, []
	record = frappe.get_doc("Inpatient Record", filters.inpatient_record)
	beds = bed_rows(record)
	invoices = invoice_rows(record)
	deposits = deposit_rows(record)
	return get_columns(), beds + invoices + deposits, None, None, get_summary(beds, invoices, deposits)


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
	"""Days in bed, minimum one. A started day is a full day unless Shifa Settings say otherwise,
	the same rule the invoice uses."""
	days = flt(time_diff_in_hours(get_datetime(check_out or now_datetime()), get_datetime(check_in))) / 24
	if cint(frappe.db.get_single_value("Shifa Settings", "round_up_bed_days")):
		days = math.ceil(days - 1e-6)
	return max(1, flt(days, 2))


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
				outstanding=0 if occ.invoiced else days * rate,
				status=_("Invoiced") if occ.invoiced else (_("Current") if not occ.left else _("Not Invoiced")),
				invoiced=occ.invoiced,
			)
		)
	return rows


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


def get_summary(beds, invoices, deposits):
	unbilled_beds = sum(r.outstanding for r in beds)
	invoiced = sum(r.amount for r in invoices)
	unpaid_invoices = sum(r.outstanding for r in invoices)
	free_deposits = -sum(r.outstanding for r in deposits)
	balance = unbilled_beds + unpaid_invoices - free_deposits
	return [
		{"label": _("Bed Days Not Invoiced"), "value": unbilled_beds, "datatype": "Currency"},
		{"label": _("Invoiced"), "value": invoiced, "datatype": "Currency"},
		{"label": _("Deposits Received"), "value": -sum(r.amount for r in deposits), "datatype": "Currency"},
		{
			"label": _("Balance Due") if balance >= 0 else _("Refund Due"),
			"value": abs(balance),
			"datatype": "Currency",
			"indicator": "Red" if balance > 0 else "Green",
		},
	]
