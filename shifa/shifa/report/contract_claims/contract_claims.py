"""The month's claim to each contracted company or insurer: one line per covered visit."""

import frappe
from frappe import _
from frappe.utils import flt, get_first_day, get_last_day, getdate, nowdate

from shifa.accounts.contracts import CONTRACT_SHARE


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.from_date = getdate(filters.get("from_date") or get_first_day(nowdate()))
	filters.to_date = getdate(filters.get("to_date") or get_last_day(nowdate()))
	rows = get_data(filters)
	return get_columns(), rows, None, None, get_summary(rows)


def get_columns():
	return [
		{"fieldname": "posting_date", "label": _("Date"), "fieldtype": "Date", "width": 95},
		{"fieldname": "contract", "label": _("Payer Contract"), "fieldtype": "Link", "options": "Payer Contract", "width": 150},
		{"fieldname": "patient_name", "label": _("Patient Name"), "fieldtype": "Data", "width": 170},
		{"fieldname": "member_id", "label": _("Member ID"), "fieldtype": "Data", "width": 110},
		{"fieldname": "approval_number", "label": _("Approval Number"), "fieldtype": "Data", "width": 110},
		{"fieldname": "invoice", "label": _("Invoice"), "fieldtype": "Link", "options": "Sales Invoice", "width": 150},
		{"fieldname": "patient_invoice", "label": _("Patient Invoice"), "fieldtype": "Link", "options": "Sales Invoice", "width": 150},
		{"fieldname": "patient_paid", "label": _("Patient Share"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "claimed", "label": _("Claimed"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "outstanding", "label": _("Outstanding"), "fieldtype": "Currency", "width": 120},
	]


def get_data(filters):
	conditions = {
		"docstatus": 1,
		"shifa_contract_role": CONTRACT_SHARE,
		"posting_date": ("between", (filters.from_date, filters.to_date)),
	}
	if filters.get("contract"):
		conditions["shifa_payer_contract"] = filters.contract
	if filters.get("company"):
		conditions["company"] = filters.company
	invoices = frappe.get_all(
		"Sales Invoice",
		filters=conditions,
		fields=[
			"name", "posting_date", "shifa_payer_contract", "patient", "patient_name",
			"shifa_contract_pair", "grand_total", "outstanding_amount", "shifa_approval_number",
		],
		order_by="shifa_payer_contract asc, posting_date asc",
	)
	members = dict(
		frappe.get_all(
			"Patient",
			filters={"name": ("in", list({i.patient for i in invoices}) or [""])},
			fields=["name", "shifa_member_id"],
			as_list=True,
		)
	)
	pair_totals = dict(
		frappe.get_all(
			"Sales Invoice",
			filters={"name": ("in", [i.shifa_contract_pair for i in invoices if i.shifa_contract_pair] or [""])},
			fields=["name", "grand_total"],
			as_list=True,
		)
	)
	return [
		frappe._dict(
			posting_date=inv.posting_date,
			contract=inv.shifa_payer_contract,
			patient_name=inv.patient_name,
			member_id=members.get(inv.patient),
			approval_number=inv.shifa_approval_number,
			invoice=inv.name,
			patient_invoice=inv.shifa_contract_pair,
			patient_paid=flt(pair_totals.get(inv.shifa_contract_pair)),
			claimed=flt(inv.grand_total),
			outstanding=flt(inv.outstanding_amount),
		)
		for inv in invoices
	]


def get_summary(rows):
	claimed = sum(r.claimed for r in rows)
	outstanding = sum(r.outstanding for r in rows)
	return [
		{"label": _("Visits"), "value": len(rows), "datatype": "Int"},
		{"label": _("Claimed"), "value": claimed, "datatype": "Currency", "indicator": "Blue"},
		{"label": _("Received"), "value": claimed - outstanding, "datatype": "Currency", "indicator": "Green"},
		{"label": _("Outstanding"), "value": outstanding, "datatype": "Currency", "indicator": "Red"},
	]
