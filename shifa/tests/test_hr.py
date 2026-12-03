import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt, getdate, nowdate

from shifa.hr.payroll import DOCTOR_SHARE_COMPONENT, ON_CALL_COMPONENT, post_doctor_shares, post_on_call_duties
from shifa.setup.hr import (
	BASIC,
	DEPARTMENTS,
	EMPLOYEE_SS,
	EMPLOYER_SS,
	STRUCTURE,
	holiday_list_name,
	setup_hr,
)
from shifa.setup.outpatient import setup_outpatient
from shifa.shifa.report.on_call_summary.on_call_summary import execute as on_call_summary
from shifa.tests.test_accounts import make_invoice, make_patient, make_practitioner

BASE = 1_000_000


def company():
	return frappe.db.get_value("Company", {}, "name")


def structure():
	return f"{STRUCTURE} - {frappe.get_cached_value('Company', company(), 'abbr')}"


def make_employee(assign=True):
	employee = frappe.get_doc(
		{
			"doctype": "Employee",
			"first_name": f"موظف {frappe.generate_hash(length=4)}",
			"gender": "Female",
			"date_of_birth": "1990-01-01",
			"date_of_joining": f"{getdate(nowdate()).year}-01-01",
			"company": company(),
			"status": "Active",
		}
	).insert(ignore_permissions=True)
	if assign:
		frappe.get_doc(
			{
				"doctype": "Salary Structure Assignment",
				"employee": employee.name,
				"salary_structure": structure(),
				"company": company(),
				"currency": frappe.get_cached_value("Company", company(), "default_currency"),
				"from_date": employee.date_of_joining,
				"base": BASE,
			}
		).insert(ignore_permissions=True).submit()
	return employee


def duty(employee, duty_type, amount=None, date=None):
	doc = frappe.get_doc(
		{"doctype": "On Call Duty", "employee": employee.name, "duty_date": date or nowdate(), "duty_type": duty_type, "amount": amount}
	)
	doc.insert(ignore_permissions=True)
	doc.submit()
	return doc


class TestHospitalHR(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_hr()
		frappe.db.set_single_value("Shifa Settings", {"on_call_day_rate": 25000, "on_call_night_rate": 40000})

	def test_masters_created(self):
		year = getdate(nowdate()).year
		holidays = frappe.get_doc("Holiday List", holiday_list_name(year))
		dates = {getdate(h.holiday_date) for h in holidays.holidays}
		self.assertIn(getdate(f"{year}-07-14"), dates)
		self.assertTrue(all(d.strftime("%A") == "Friday" for d in dates if d.month == 2))
		self.assertTrue(frappe.db.exists("Holiday List", holiday_list_name(year + 1)))
		self.assertEqual(frappe.get_cached_value("Company", company(), "default_holiday_list"), holiday_list_name(year))
		for department in DEPARTMENTS:
			self.assertTrue(frappe.db.exists("Department", {"department_name": department, "company": company()}))
		ss = frappe.get_doc("Salary Structure", structure())
		self.assertEqual(ss.docstatus, 1)
		basic = ss.earnings[0].abbr
		self.assertEqual(ss.deductions[0].formula, f"{basic} * 0.05")
		self.assertEqual(ss.employer_contributions[0].formula, f"{basic} * 0.12")

	def test_setup_is_idempotent(self):
		setup_hr()
		self.assertEqual(frappe.db.count("Salary Structure", {"name": structure()}), 1)

	def test_duty_amount_and_clash(self):
		employee = make_employee(assign=False)
		self.assertEqual(flt(duty(employee, "Night Duty").amount), 40000)
		self.assertEqual(flt(duty(employee, "Day Duty").amount), 25000)
		self.assertRaises(frappe.ValidationError, duty, employee, "24-Hour Duty")
		other = make_employee(assign=False)
		self.assertEqual(flt(duty(other, "24-Hour Duty").amount), 65000)

	def test_on_call_goes_to_salary_slip(self):
		from hrms.payroll.doctype.salary_structure.salary_structure import make_salary_slip

		employee = make_employee()
		unassigned = make_employee(assign=False)
		duties = [duty(employee, "Night Duty"), duty(employee, "Day Duty")]
		duty(unassigned, "Night Duty")

		_c, rows, _m, _ch, _s = on_call_summary({"employee": employee.name, "from_date": nowdate(), "to_date": nowdate()})
		self.assertEqual((rows[0].day, rows[0].night, flt(rows[0].unposted)), (1, 1, 65000))

		result = post_on_call_duties(company(), nowdate(), nowdate())
		mine = [n for n in result.created if frappe.db.get_value("Additional Salary", n, "employee") == employee.name]
		self.assertEqual(len(mine), 1)
		self.assertEqual(flt(frappe.db.get_value("Additional Salary", mine[0], "amount")), 65000)
		self.assertIn(unassigned.employee_name, [s["name"] for s in result.skipped])
		for d in duties:
			self.assertEqual(frappe.db.get_value("On Call Duty", d.name, "additional_salary"), mine[0])
		self.assertRaises(frappe.ValidationError, frappe.get_doc("On Call Duty", duties[0].name).cancel)

		again = post_on_call_duties(company(), nowdate(), nowdate())
		self.assertFalse([n for n in again.created if frappe.db.get_value("Additional Salary", n, "employee") == employee.name])

		slip = make_salary_slip(structure(), employee=employee.name, posting_date=nowdate())
		earnings = {d.salary_component: flt(d.amount) for d in slip.earnings}
		deductions = {d.salary_component: flt(d.amount) for d in slip.deductions}
		self.assertEqual(earnings[ON_CALL_COMPONENT], 65000)
		self.assertIn(BASIC, earnings)
		self.assertAlmostEqual(deductions[EMPLOYEE_SS], earnings[BASIC] * 0.05, places=0)
		employer = {d.salary_component: flt(d.amount) for d in slip.employer_contributions}
		self.assertAlmostEqual(employer[EMPLOYER_SS], earnings[BASIC] * 0.12, places=0)

	def test_doctor_share_to_payroll(self):
		setup_outpatient()
		employee = make_employee()
		doctor = make_practitioner()
		doctor.db_set("employee", employee.name)
		outside = make_practitioner()
		for practitioner in (doctor, outside):
			frappe.get_doc(
				{"doctype": "Doctor Share Rule", "practitioner": practitioner.name, "applies_to": "All Services", "share_type": "Percentage", "share_value": 50}
			).insert(ignore_permissions=True)
		patient = make_patient()
		make_invoice(patient, doctor, 40000)
		make_invoice(patient, outside, 10000)

		result = post_doctor_shares(company(), nowdate(), nowdate())
		mine = frappe.get_all(
			"Additional Salary",
			filters={"employee": employee.name, "salary_component": DOCTOR_SHARE_COMPONENT, "docstatus": 1},
			pluck="amount",
		)
		self.assertEqual([flt(a) for a in mine], [20000])
		self.assertIn(outside.practitioner_name, [s["name"] for s in result.skipped])

		again = post_doctor_shares(company(), nowdate(), nowdate())
		self.assertIn(doctor.practitioner_name, [s["name"] for s in again.skipped])
