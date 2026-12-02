"""Turn hospital work (on-call duties, doctor shares) into Additional Salary for the next payroll run."""

import frappe
from frappe import _
from frappe.utils import flt, getdate

ON_CALL_COMPONENT = "مخصصات الخفارات"
DOCTOR_SHARE_COMPONENT = "حصة الطبيب"


@frappe.whitelist()
def post_on_call_duties(company, from_date, to_date, payroll_date=None):
	"""One Additional Salary per employee for the submitted duties not yet in payroll."""
	frappe.has_permission("Additional Salary", "create", throw=True)
	from_date, to_date = getdate(from_date), getdate(to_date)
	duties = frappe.get_all(
		"On Call Duty",
		filters={
			"company": company,
			"docstatus": 1,
			"duty_date": ("between", (from_date, to_date)),
			"additional_salary": ("is", "not set"),
		},
		fields=["name", "employee", "employee_name", "amount"],
		order_by="employee, duty_date",
	)
	by_employee = {}
	for duty in duties:
		by_employee.setdefault(duty.employee, []).append(duty)

	result = frappe._dict(created=[], skipped=[])
	for employee, rows in by_employee.items():
		amount = sum(flt(r.amount) for r in rows)
		if amount <= 0:
			continue
		reason = _cannot_pay(employee, payroll_date or to_date)
		if reason:
			result.skipped.append({"name": rows[0].employee_name or employee, "reason": reason})
			continue
		name = _additional_salary(employee, company, ON_CALL_COMPONENT, amount, payroll_date or to_date)
		frappe.db.set_value("On Call Duty", {"name": ("in", [r.name for r in rows])}, "additional_salary", name)
		result.created.append(name)
	return result


@frappe.whitelist()
def post_doctor_shares(company, from_date, to_date, payroll_date=None):
	"""Pay each doctor who is also an employee their share for the period through payroll.

	Doctors without an Employee record are listed as skipped, to be paid outside payroll."""
	from shifa.shifa.report.doctor_shares.doctor_shares import get_lines, summarise

	frappe.has_permission("Additional Salary", "create", throw=True)
	from_date, to_date = getdate(from_date), getdate(to_date)
	payroll_date = getdate(payroll_date or to_date)
	lines = get_lines(frappe._dict(company=company, from_date=from_date, to_date=to_date))
	employees = dict(
		frappe.get_all(
			"Healthcare Practitioner",
			filters={"name": ("in", list({line.practitioner for line in lines}) or [""])},
			fields=["name", "employee"],
			as_list=True,
		)
	)

	result = frappe._dict(created=[], skipped=[])
	for row in summarise(lines):
		if flt(row.share) <= 0:
			continue
		employee = employees.get(row.practitioner)
		if not employee:
			result.skipped.append({"name": row.practitioner_name, "reason": _("Not linked to an employee")})
			continue
		if _already_posted(employee, DOCTOR_SHARE_COMPONENT, from_date, to_date, payroll_date):
			result.skipped.append({"name": row.practitioner_name, "reason": _("Already posted for this period")})
			continue
		reason = _cannot_pay(employee, payroll_date)
		if reason:
			result.skipped.append({"name": row.practitioner_name, "reason": reason})
			continue
		result.created.append(
			_additional_salary(employee, company, DOCTOR_SHARE_COMPONENT, row.share, payroll_date)
		)
	return result


def _cannot_pay(employee, payroll_date):
	status, joined = frappe.db.get_value("Employee", employee, ["status", "date_of_joining"])
	if status != "Active":
		return _("Employee is not active")
	if joined and getdate(joined) > getdate(payroll_date):
		return _("Joined after the payroll date")
	if not frappe.db.exists(
		"Salary Structure Assignment",
		{"employee": employee, "docstatus": 1, "from_date": ("<=", payroll_date)},
	):
		return _("No salary structure assigned")


def _already_posted(employee, component, from_date, to_date, payroll_date):
	return frappe.db.exists(
		"Additional Salary",
		{
			"employee": employee,
			"salary_component": component,
			"docstatus": 1,
			"payroll_date": ("between", (min(from_date, payroll_date), max(to_date, payroll_date))),
		},
	)


def _additional_salary(employee, company, component, amount, payroll_date):
	doc = frappe.get_doc(
		{
			"doctype": "Additional Salary",
			"employee": employee,
			"company": company,
			"salary_component": component,
			"amount": flt(amount),
			"payroll_date": payroll_date,
			"currency": frappe.get_cached_value("Company", company, "default_currency"),
			"overwrite_salary_structure_amount": 0,
		}
	)
	doc.insert(ignore_permissions=True)
	doc.submit()
	return doc.name
