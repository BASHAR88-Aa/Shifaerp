from datetime import date, datetime

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, nowdate

from shifa.hr.roster import merge_runs, on_duty, rotation, shift_window
from shifa.setup.hr import setup_hr
from shifa.setup.roster import ROSTER_SHIFTS, setup_roster
from shifa.shifa.report.on_duty_now.on_duty_now import execute as on_duty_now

MORNING, EVENING, NIGHT, DAY12, ON_CALL = (s[0] for s in ROSTER_SHIFTS)


def company():
	return frappe.db.get_value("Company", {}, "name")


def make_employee(department=None):
	return frappe.get_doc(
		{
			"doctype": "Employee",
			"first_name": f"ممرض {frappe.generate_hash(length=4)}",
			"gender": "Female",
			"date_of_birth": "1990-01-01",
			"date_of_joining": "2020-01-01",
			"company": company(),
			"department": department,
			"status": "Active",
		}
	).insert(ignore_permissions=True)


def assign(employee, shift_type, start, end=None):
	doc = frappe.get_doc(
		{
			"doctype": "Shift Assignment",
			"employee": employee,
			"shift_type": shift_type,
			"company": company(),
			"start_date": start,
			"end_date": end or start,
			"status": "Active",
		}
	)
	doc.insert(ignore_permissions=True)
	doc.submit()
	return doc


class TestRoster(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_hr()
		setup_roster()
		frappe.db.set_single_value("Shifa Settings", "min_rest_hours", 8)
		cls.nurses = [make_employee().name for _i in range(4)]

	def test_rotation_as_in_odoo(self):
		# 8 days x 4 nurses with two days off in eight: 24 shifts; on the first day the staggered
		# nurses cover morning, evening and night
		plan = rotation(self.nurses, "2027-01-01", "2027-01-08", "M,M,E,E,N,N,O,O")
		self.assertEqual(len(plan), 24)
		first_day = {shift for _e, day, shift in plan if getdate(day) == date(2027, 1, 1)}
		self.assertEqual(first_day, {MORNING, EVENING, NIGHT})
		# consecutive days of the same shift become one assignment
		runs = [r for r in merge_runs(plan) if r[0] == self.nurses[0]]
		self.assertEqual(
			[(r[1], str(r[2]), str(r[3])) for r in runs],
			[
				(MORNING, "2027-01-01", "2027-01-02"),
				(EVENING, "2027-01-03", "2027-01-04"),
				(NIGHT, "2027-01-05", "2027-01-06"),
			],
		)
		self.assertRaises(frappe.ValidationError, rotation, self.nurses, "2027-01-01", "2027-01-08", "M,X")
		# a night shift ends the next morning
		self.assertEqual(shift_window(NIGHT, "2027-01-01"), (datetime(2027, 1, 1, 20), datetime(2027, 1, 2, 8)))

	def test_rest_and_overlap(self):
		nurse = make_employee().name
		assign(nurse, NIGHT, "2027-02-01")
		# the night ends at 08:00 on the 2nd and the morning starts at 08:00: no rest
		self.assertRaises(frappe.ValidationError, assign, nurse, MORNING, "2027-02-02")
		# a 12-hour day shift ending at 20:00 when the night starts: no rest either
		self.assertRaises(frappe.ValidationError, assign, nurse, DAY12, "2027-02-01")
		# on call is exempt from the rest rule but not from overlaps
		assign(nurse, ON_CALL, "2027-02-02")
		# night until 08:00 then evening from 14:00 is only 6 hours of rest; the next day is fine
		other = make_employee().name
		assign(other, NIGHT, "2027-02-01")
		self.assertRaises(frappe.ValidationError, assign, other, EVENING, "2027-02-02")
		assign(other, EVENING, "2027-02-03")

	def test_roster_generates_shift_assignments(self):
		roster = frappe.get_doc(
			{
				"doctype": "Duty Roster",
				"title": "العناية - كانون الثاني",
				"company": company(),
				"from_date": "2027-03-01",
				"to_date": "2027-03-08",
				"pattern": "M,M,E,E,N,N,O,O",
				"stagger": 1,
				"employees": [{"employee": e} for e in (make_employee().name for _i in range(4))],
			}
		).insert(ignore_permissions=True)
		self.assertEqual(roster.generate(), 24)
		roster.reload()
		self.assertEqual(roster.status, "Generated")
		self.assertEqual(len(roster.assignments()), 12)  # runs of two days
		# generating again replaces the roster's shifts instead of clashing with them
		self.assertEqual(roster.generate(), 24)
		self.assertEqual(len(roster.assignments()), 12)
		self.assertEqual(frappe.db.count("Shift Assignment", {"shifa_duty_roster": roster.name}), 12)

		# a pattern without rest is refused as a whole
		tight = frappe.get_doc(
			{
				"doctype": "Duty Roster",
				"title": "ضيق",
				"company": company(),
				"from_date": "2027-04-01",
				"to_date": "2027-04-04",
				"pattern": "N,M",
				"stagger": 0,
				"employees": [{"employee": make_employee().name}],
			}
		).insert(ignore_permissions=True)
		self.assertRaises(frappe.ValidationError, tight.generate)

	def test_on_duty_now(self):
		department = frappe.db.get_value("Department", {"is_group": 0, "company": company()}, "name")
		nurse = make_employee(department).name
		doctor = make_employee(department).name
		at = datetime.combine(getdate(nowdate()), datetime.min.time()).replace(hour=2)
		yesterday = add_days(nowdate(), -1)
		# a night shift that began yesterday evening, and a night on-call duty
		assign(nurse, NIGHT, yesterday)
		duty = frappe.get_doc(
			{"doctype": "On Call Duty", "employee": doctor, "duty_date": yesterday, "duty_type": "Night Duty", "company": company()}
		).insert(ignore_permissions=True)
		duty.submit()

		rows = on_duty(at=at, department=department)
		self.assertEqual({r.employee for r in rows} & {nurse, doctor}, {nurse, doctor})
		self.assertTrue(next(r for r in rows if r.employee == doctor).on_call)
		# at noon neither is on duty
		noon = at.replace(hour=12)
		self.assertFalse({r.employee for r in on_duty(at=noon, department=department)} & {nurse, doctor})
		_c, report_rows, _m, _chart, summary = on_duty_now({"at": str(at), "department": department})
		self.assertIn(nurse, {r.employee for r in report_rows})
		self.assertGreaterEqual(summary[1]["value"], 1)
