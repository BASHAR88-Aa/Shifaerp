"""A department's duty roster: a rotation pattern over a period, turned into HRMS Shift
Assignments (shifa.hr.roster)."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate

from shifa.hr.roster import merge_runs, parse_pattern, rotation


class DutyRoster(Document):
	def validate(self):
		if self.from_date and self.to_date and getdate(self.to_date) < getdate(self.from_date):
			frappe.throw(_("The end date must be after the start date."))
		parse_pattern(self.pattern)
		seen = set()
		for row in self.employees:
			if row.employee in seen:
				frappe.throw(_("Row {0}: {1} is listed twice").format(row.idx, row.employee_name or row.employee))
			seen.add(row.employee)

	def on_trash(self):
		self.remove_assignments()

	def assignments(self):
		return frappe.get_all(
			"Shift Assignment", filters={"shifa_duty_roster": self.name, "docstatus": ("<", 2)}, pluck="name"
		)

	def remove_assignments(self):
		for name in self.assignments():
			assignment = frappe.get_doc("Shift Assignment", name)
			if assignment.docstatus == 1:
				assignment.flags.ignore_permissions = True
				assignment.cancel()
			frappe.delete_doc("Shift Assignment", name, ignore_permissions=True, force=True)

	@frappe.whitelist()
	def generate(self):
		"""One submitted Shift Assignment per run of the same shift; the roster's earlier ones are
		removed first. All or nothing: an overlap or too little rest stops the whole roster."""
		self.check_permission("write")
		self.remove_assignments()
		plan = rotation([row.employee for row in self.employees], self.from_date, self.to_date, self.pattern, self.stagger)
		count = 0
		for employee, shift_type, start, end in merge_runs(plan):
			assignment = frappe.get_doc(
				{
					"doctype": "Shift Assignment",
					"employee": employee,
					"shift_type": shift_type,
					"company": self.company,
					"start_date": start,
					"end_date": end,
					"status": "Active",
					"shifa_duty_roster": self.name,
				}
			)
			assignment.flags.ignore_permissions = True
			assignment.insert()
			assignment.submit()
			count += (end - start).days + 1
		self.db_set({"status": "Generated", "shift_count": count})
		return count
