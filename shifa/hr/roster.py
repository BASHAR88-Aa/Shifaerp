"""Duty rosters on HRMS shifts: a rotation pattern (M,M,E,E,N,N,O,O) turned into Shift Assignments,
the rest every employee must have between two shifts, and who is on duty now.

Shift types are HRMS Shift Types with a short code (M, E, N...) and an "On-Call" mark. Between two
shifts of the same employee there must be at least the Shifa Settings "Minimum Rest Between
Shifts" hours, unless one of them is on call; two shifts may never overlap. The rule is the one of
the hospital's Odoo module and is checked on every Shift Assignment, made by the roster or by hand.
"""

from datetime import datetime, timedelta

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, flt, get_datetime, get_time, getdate, now_datetime

OFF_CODES = ("O", "OFF", "-")
DEFAULT_REST_HOURS = 8
# On-call duties (On Call Duty) start at 08:00: a day duty runs to 20:00, a night duty from 20:00
# to 08:00 the next day, a 24-hour duty to 08:00 the next day.
ON_CALL_DAY_START = 8
ON_CALL_WINDOWS = {"Day Duty": (8, 12), "Night Duty": (20, 12), "24-Hour Duty": (8, 24)}


# ---------- shift types ----------


def shift_info(shift_type):
	info = frappe.get_cached_value(
		"Shift Type", shift_type, ["start_time", "end_time", "shifa_on_call"], as_dict=True
	)
	if not info:
		frappe.throw(_("Shift Type {0} not found").format(shift_type))
	return info


def shift_window(shift_type, day):
	"""(start, end) datetimes of a shift worked on a day; a shift ending at or before its start
	time ends the next day (a night shift)."""
	info = shift_info(shift_type)
	day = getdate(day)
	start = datetime.combine(day, get_time(info.start_time))
	end = datetime.combine(day, get_time(info.end_time))
	if end <= start:
		end += timedelta(days=1)
	return start, end


def shift_codes():
	"""Code (upper case) -> Shift Type."""
	return {
		(code or "").strip().upper(): name
		for name, code in frappe.get_all("Shift Type", fields=["name", "shifa_code"], as_list=True)
		if code and code.strip()
	}


def parse_pattern(pattern):
	"""Shift types of the comma separated codes; None for a day off (O, OFF or -)."""
	codes = [code.strip() for code in (pattern or "").split(",") if code.strip()]
	if not codes:
		frappe.throw(_("The rotation pattern is empty."))
	known = shift_codes()
	result = []
	for code in codes:
		if code.upper() in OFF_CODES:
			result.append(None)
		elif code.upper() in known:
			result.append(known[code.upper()])
		else:
			frappe.throw(_("Unknown shift code: {0}").format(code))
	return result


def rotation(employees, from_date, to_date, pattern, stagger=True):
	"""[(employee, date, shift type)] for the period, as the Odoo module rotates it: the pattern
	repeats; with a staggered start each employee begins len(pattern) // employees days further
	along it, so every shift is covered every day."""
	pattern = parse_pattern(pattern) if isinstance(pattern, str) else pattern
	from_date = getdate(from_date)
	days = date_diff(to_date, from_date) + 1
	if days <= 0:
		frappe.throw(_("The end date must be after the start date."))
	step = max(1, len(pattern) // max(1, len(employees))) if stagger else 0
	plan = []
	for index, employee in enumerate(employees):
		offset = index * step
		for day in range(days):
			shift = pattern[(day + offset) % len(pattern)]
			if shift:
				plan.append((employee, add_days(from_date, day), shift))
	return plan


def merge_runs(plan):
	"""Consecutive days of the same shift of an employee as one assignment: (employee, shift, from, to)."""
	runs = []
	for employee, day, shift in sorted(plan, key=lambda p: (p[0], getdate(p[1]))):
		day = getdate(day)
		last = runs[-1] if runs else None
		if last and last[0] == employee and last[1] == shift and add_days(last[3], 1) == day:
			last[3] = day
		else:
			runs.append([employee, shift, day, day])
	return [tuple(run) for run in runs]


# ---------- rest and overlap ----------


def minimum_rest_hours():
	value = frappe.db.get_single_value("Shifa Settings", "min_rest_hours")
	return flt(value) if value is not None else DEFAULT_REST_HOURS


def instances(shift_type, start_date, end_date, within=None):
	"""[(start, end, day, on_call)] for each day of an assignment, only the days within (from, to)."""
	start_date = getdate(start_date)
	end_date = getdate(end_date) if end_date else None
	low, high = (getdate(within[0]), getdate(within[1])) if within else (start_date, end_date)
	first = max(start_date, low) if low else start_date
	last = min(end_date, high) if end_date and high else (end_date or high)
	on_call = cint(shift_info(shift_type).shifa_on_call)
	result = []
	day = first
	while day <= last:
		start, end = shift_window(shift_type, day)
		result.append((start, end, day, on_call))
		day = add_days(day, 1)
	return result


def check_rest(doc, method=None):
	"""Shift Assignment validate: no overlap with the employee's other shifts, and the minimum rest
	between them unless one of the two is on call."""
	if doc.get("status") == "Inactive" or not doc.employee or not doc.shift_type or not doc.start_date:
		return
	# an open-ended assignment is checked over its first month
	end_date = doc.end_date or add_days(doc.start_date, 30)
	window = (add_days(doc.start_date, -2), add_days(end_date, 2))
	mine = instances(doc.shift_type, doc.start_date, end_date)
	others = []
	for other in frappe.get_all(
		"Shift Assignment",
		filters={
			"employee": doc.employee,
			"docstatus": 1,
			"status": "Active",
			"name": ("!=", doc.name or ""),
			"start_date": ("<=", window[1]),
		},
		fields=["shift_type", "start_date", "end_date"],
	):
		if other.end_date and getdate(other.end_date) < getdate(window[0]):
			continue
		others += instances(other.shift_type, other.start_date, other.end_date, within=window)

	rest = timedelta(hours=minimum_rest_hours())
	name = doc.get("employee_name") or doc.employee
	# the days of this assignment one after the other (a run of 12-hour shifts), then each of them
	# against every other shift of the employee
	for first, second in zip(mine, mine[1:]):
		_clash(first, second, rest, name)
	for a in mine:
		for b in others:
			_clash(*sorted((a, b)), rest, name)


def _clash(first, second, rest, employee_name):
	start_1, end_1, day_1, on_call_1 = first
	start_2, end_2, day_2, on_call_2 = second
	if start_2 < end_1:
		frappe.throw(
			_("{0} already has a shift on {1}.").format(employee_name, frappe.format(day_1, "Date")),
			title=_("Overlapping Shifts"),
		)
	if start_2 - end_1 < rest and not (on_call_1 or on_call_2):
		frappe.throw(
			_("{0} needs at least {1} hours of rest between the shifts of {2} and {3}.").format(
				employee_name,
				f"{rest.total_seconds() / 3600:g}",
				frappe.format(min(day_1, day_2), "Date"),
				frappe.format(max(day_1, day_2), "Date"),
			),
			title=_("Minimum Rest Between Shifts"),
		)


# ---------- who is on duty now ----------


def on_duty(at=None, company=None, department=None, designation=None):
	"""Employees working at a moment: their Shift Assignments, and their submitted on-call duties."""
	at = get_datetime(at or now_datetime())
	today = at.date()
	yesterday = add_days(today, -1)
	rows = []

	filters = {"docstatus": 1, "status": "Active", "start_date": ("<=", today)}
	if company:
		filters["company"] = company
	for assignment in frappe.get_all(
		"Shift Assignment", filters=filters, fields=["employee", "shift_type", "start_date", "end_date"]
	):
		if assignment.end_date and getdate(assignment.end_date) < yesterday:
			continue
		for day in (yesterday, today):
			if getdate(assignment.start_date) <= day and (not assignment.end_date or day <= getdate(assignment.end_date)):
				start, end = shift_window(assignment.shift_type, day)
				if start <= at < end:
					rows.append(
						frappe._dict(
							employee=assignment.employee,
							duty=assignment.shift_type,
							source=_("Shift"),
							on_call=cint(shift_info(assignment.shift_type).shifa_on_call),
							from_time=start,
							to_time=end,
						)
					)

	duty_filters = {"docstatus": 1, "duty_date": ("in", [yesterday, today])}
	if company:
		duty_filters["company"] = company
	for duty in frappe.get_all("On Call Duty", filters=duty_filters, fields=["employee", "duty_date", "duty_type"]):
		begins, hours = ON_CALL_WINDOWS.get(duty.duty_type, (ON_CALL_DAY_START, 24))
		start = datetime.combine(getdate(duty.duty_date), datetime.min.time()) + timedelta(hours=begins)
		end = start + timedelta(hours=hours)
		if start <= at < end:
			rows.append(
				frappe._dict(
					employee=duty.employee,
					duty=_(duty.duty_type),
					source=_("On-Call"),
					on_call=1,
					from_time=start,
					to_time=end,
				)
			)

	employees = {
		e.name: e
		for e in frappe.get_all(
			"Employee",
			filters={"name": ("in", list({r.employee for r in rows}) or [""])},
			fields=["name", "employee_name", "department", "designation", "cell_number"],
		)
	}
	result = []
	for row in rows:
		employee = employees.get(row.employee)
		if not employee:
			continue
		if department and employee.department != department:
			continue
		if designation and employee.designation != designation:
			continue
		row.update(
			employee_name=employee.employee_name,
			department=employee.department,
			designation=employee.designation,
			cell_number=employee.cell_number,
		)
		result.append(row)
	result.sort(key=lambda r: (r.department or "", r.designation or "", r.employee_name or ""))
	return result


def unique_code(doc, method=None):
	"""Shift Type validate: a code names one shift type, whatever its case."""
	code = (doc.get("shifa_code") or "").strip().upper()
	if not code:
		return
	if code in OFF_CODES:
		frappe.throw(_("{0} means a day off in rotation patterns; choose another code.").format(code))
	doc.shifa_code = code
	for name, other in frappe.get_all("Shift Type", filters={"name": ("!=", doc.name)}, fields=["name", "shifa_code"], as_list=True):
		if (other or "").strip().upper() == code:
			frappe.throw(_("The shift code {0} is already used by {1}.").format(code, name))
