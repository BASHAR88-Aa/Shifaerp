"""What each doctor earned from invoiced services in a period, by their share rules.

Returns (credit notes) count negative, so a refunded service takes the share back.
"""

import frappe
from frappe import _
from frappe.utils import flt, get_first_day, getdate, nowdate

from shifa.overrides.sales_invoice import practitioner_of
from shifa.shifa.doctype.doctor_share_rule.doctor_share_rule import compute_share, get_rules, match_rule


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.from_date = getdate(filters.get("from_date") or get_first_day(nowdate()))
	filters.to_date = getdate(filters.get("to_date") or nowdate())
	lines = get_lines(filters)
	if filters.get("group_by_practitioner"):
		rows = summarise(lines)
		return summary_columns(), rows, None, None, get_summary(lines)
	return detail_columns(), lines, None, None, get_summary(lines)


def detail_columns():
	return [
		{"fieldname": "practitioner_name", "label": _("Practitioner"), "fieldtype": "Data", "width": 160},
		{"fieldname": "posting_date", "label": _("Date"), "fieldtype": "Date", "width": 95},
		{"fieldname": "invoice", "label": _("Invoice"), "fieldtype": "Link", "options": "Sales Invoice", "width": 150},
		{"fieldname": "patient_name", "label": _("Patient Name"), "fieldtype": "Data", "width": 150},
		{"fieldname": "item_code", "label": _("Item"), "fieldtype": "Link", "options": "Item", "width": 150},
		{"fieldname": "qty", "label": _("Qty"), "fieldtype": "Float", "width": 60},
		{"fieldname": "net_amount", "label": _("Net Amount"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "share_basis", "label": _("Share Rule"), "fieldtype": "Data", "width": 110},
		{"fieldname": "share", "label": _("Doctor Share"), "fieldtype": "Currency", "width": 120},
	]


def summary_columns():
	return [
		{"fieldname": "practitioner", "label": _("Practitioner"), "fieldtype": "Link", "options": "Healthcare Practitioner", "width": 150},
		{"fieldname": "practitioner_name", "label": _("Practitioner Name"), "fieldtype": "Data", "width": 180},
		{"fieldname": "services", "label": _("Services"), "fieldtype": "Int", "width": 90},
		{"fieldname": "net_amount", "label": _("Net Amount"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "share", "label": _("Doctor Share"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "hospital_share", "label": _("Hospital Share"), "fieldtype": "Currency", "width": 140},
	]


def get_lines(filters):
	si = frappe.qb.DocType("Sales Invoice")
	sii = frappe.qb.DocType("Sales Invoice Item")
	query = (
		frappe.qb.from_(sii)
		.join(si)
		.on(sii.parent == si.name)
		.select(
			si.name.as_("invoice"),
			si.posting_date,
			si.patient_name,
			si.ref_practitioner,
			sii.practitioner,
			sii.reference_dt,
			sii.reference_dn,
			sii.item_code,
			sii.item_group,
			sii.qty,
			sii.base_net_amount.as_("net_amount"),
		)
		.where(
			(si.docstatus == 1)
			& (si.posting_date >= filters.from_date)
			& (si.posting_date <= filters.to_date)
		)
		.orderby(si.posting_date)
	)
	if filters.get("company"):
		query = query.where(si.company == filters.company)
	raw = query.run(as_dict=True)

	for row in raw:
		# invoices billed before Shifa filled the line's doctor: read it from the billed service
		row.practitioner = (
			row.practitioner or practitioner_of(row.reference_dt, row.reference_dn) or row.ref_practitioner
		)
	raw = [r for r in raw if r.practitioner]
	if filters.get("practitioner"):
		raw = [r for r in raw if r.practitioner == filters.practitioner]

	rules = get_rules({r.practitioner for r in raw})
	names = dict(
		frappe.get_all(
			"Healthcare Practitioner",
			filters={"name": ("in", list({r.practitioner for r in raw}) or [""])},
			fields=["name", "practitioner_name"],
			as_list=True,
		)
	)
	lines = []
	for row in raw:
		rule = match_rule(rules, row.practitioner, row.item_code, row.item_group)
		row.practitioner_name = names.get(row.practitioner, row.practitioner)
		row.share = compute_share(rule, row.net_amount, row.qty)
		row.share_basis = (
			(f"{flt(rule.share_value):g}%" if rule.share_type == "Percentage" else _("Fixed")) if rule else _("No Rule")
		)
		lines.append(row)
	return lines


def summarise(lines):
	by_doctor = {}
	for line in lines:
		row = by_doctor.setdefault(
			line.practitioner,
			frappe._dict(practitioner=line.practitioner, practitioner_name=line.practitioner_name, services=0, net_amount=0, share=0),
		)
		row.services += 1 if flt(line.qty) >= 0 else -1
		row.net_amount += flt(line.net_amount)
		row.share += flt(line.share)
	for row in by_doctor.values():
		row.hospital_share = row.net_amount - row.share
	return sorted(by_doctor.values(), key=lambda r: -r.share)


def get_summary(lines):
	net = sum(flt(r.net_amount) for r in lines)
	share = sum(flt(r.share) for r in lines)
	unruled = len([r for r in lines if r.share_basis == _("No Rule")])
	summary = [
		{"label": _("Net Amount"), "value": net, "datatype": "Currency"},
		{"label": _("Doctor Shares"), "value": share, "datatype": "Currency", "indicator": "Orange"},
		{"label": _("Hospital Share"), "value": net - share, "datatype": "Currency", "indicator": "Green"},
	]
	if unruled:
		summary.append({"label": _("Lines Without a Rule"), "value": unruled, "datatype": "Int", "indicator": "Red"})
	return summary
