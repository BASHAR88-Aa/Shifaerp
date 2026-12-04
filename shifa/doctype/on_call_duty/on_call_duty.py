"""One on-call duty (خفارة) worked by an employee, paid through payroll."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class OnCallDuty(Document):
	def validate(self):
		if not flt(self.amount):
			self.amount = default_amount(self.duty_type)
		if flt(self.amount) < 0:
			frappe.throw(_("Amount cannot be negative"))
		self.validate_duplicate()

	def validate_duplicate(self):
		clash = frappe.db.get_value(
			"On Call Duty",
			{
				"employee": self.employee,
				"duty_date": self.duty_date,
				"docstatus": ("<", 2),
				"name": ("!=", self.name),
				"duty_type": ("in", clashing_types(self.duty_type)),
			},
		)
		if clash:
			frappe.throw(_("{0} already has an on-call duty on this date: {1}").format(self.employee_name or self.employee, clash))

	def on_cancel(self):
		if self.additional_salary and frappe.db.get_value("Additional Salary", self.additional_salary, "docstatus") == 1:
			frappe.throw(
				_("This duty is already in payroll. Cancel Additional Salary {0} first.").format(self.additional_salary)
			)


def clashing_types(duty_type):
	if duty_type == "24-Hour Duty":
		return ["Day Duty", "Night Duty", "24-Hour Duty"]
	return [duty_type, "24-Hour Duty"]


def default_amount(duty_type):
	day = flt(frappe.db.get_single_value("Shifa Settings", "on_call_day_rate"))
	night = flt(frappe.db.get_single_value("Shifa Settings", "on_call_night_rate"))
	return {"Day Duty": day, "Night Duty": night, "24-Hour Duty": day + night}.get(duty_type, 0)
