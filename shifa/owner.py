"""The owner's dashboard: the hospital's day on a phone. Revenue, cash in the boxes (dinars and
dollars), patients seen, beds in use, what is still owed, and the week's trend."""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate

from shifa.management import SERVICE_LINES, activity, bed_occupancy, cash_received, outstanding, revenue_by_service_line

OWNER_ROLES = {"System Manager", "Accounts Manager", "Healthcare Administrator"}
TREND_DAYS = 7


def is_owner():
	return frappe.session.user != "Guest" and bool(OWNER_ROLES & set(frappe.get_roles()))


def _cash_boxes(company):
	from erpnext.accounts.utils import get_balance_on

	boxes = []
	for account in frappe.get_all(
		"Account",
		filters={"company": company, "account_type": "Cash", "is_group": 0, "disabled": 0},
		fields=["name", "account_name", "account_currency"],
		order_by="account_currency asc, account_name asc",
	):
		balance = get_balance_on(account.name, nowdate(), in_account_currency=True)
		boxes.append({"label": _(account.account_name), "currency": account.account_currency, "balance": flt(balance)})
	return boxes


def _revenue(company, from_date, to_date):
	rows = frappe.get_all(
		"Sales Invoice",
		filters={"company": company, "docstatus": 1, "posting_date": ("between", (from_date, to_date))},
		fields=["posting_date", {"SUM": "base_grand_total", "as": "total"}],
		group_by="posting_date",
	)
	return {str(r.posting_date): flt(r.total) for r in rows}


def _top_doctors(company, day, limit=5):
	si = frappe.qb.DocType("Sales Invoice")
	sii = frappe.qb.DocType("Sales Invoice Item")
	from frappe.query_builder.functions import Sum

	rows = (
		frappe.qb.from_(sii)
		.join(si)
		.on(sii.parent == si.name)
		.select(sii.practitioner, Sum(sii.base_net_amount).as_("amount"))
		.where(
			(si.docstatus == 1) & (si.company == company) & (si.posting_date == day) & sii.practitioner.isnotnull() & (sii.practitioner != "")
		)
		.groupby(sii.practitioner)
		.orderby(Sum(sii.base_net_amount), order=frappe.qb.desc)
		.limit(limit)
		.run(as_dict=True)
	)
	return [
		{"name": frappe.db.get_value("Healthcare Practitioner", r.practitioner, "practitioner_name") or r.practitioner, "amount": flt(r.amount)}
		for r in rows
	]


@frappe.whitelist()
def get_owner_dashboard(date: str | None = None) -> dict:
	if not is_owner():
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	company = frappe.defaults.get_user_default("Company") or frappe.db.get_value("Company", {}, "name")
	day = getdate(date or nowdate())
	start = add_days(day, -(TREND_DAYS - 1))
	revenue = _revenue(company, start, day)
	trend = []
	for i in range(TREND_DAYS):
		d = add_days(start, i)
		trend.append({"date": str(d), "revenue": revenue.get(str(d), 0.0)})

	occupied, beds = bed_occupancy(company)
	patients_owe, contracts_owe = outstanding(company)
	lines = [
		{"line": _(r.line), "amount": r.amount}
		for r in revenue_by_service_line(company, day, day)
		if r.amount
	]
	return {
		"company": company,
		"currency": frappe.get_cached_value("Company", company, "default_currency"),
		"date": str(day),
		"revenue": revenue.get(str(day), 0.0),
		"cash_received": cash_received(company, day, day),
		"cash_boxes": _cash_boxes(company),
		"activity": activity(company, day, day),
		"inpatients": frappe.db.count("Inpatient Record", {"company": company, "status": "Admitted"}),
		"beds": {"occupied": occupied, "total": beds},
		"owed": {"patients": patients_owe, "contracts": contracts_owe},
		"service_lines": sorted(lines, key=lambda l: -l["amount"]),
		"top_doctors": _top_doctors(company, day),
		"trend": trend,
	}
