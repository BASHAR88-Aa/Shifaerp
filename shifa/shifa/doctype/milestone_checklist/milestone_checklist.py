"""A child's developmental milestones: each is not yet due, due, achieved (or achieved late), or
delayed (refer) once the child is older than its referral age without it."""

import frappe
from frappe.model.document import Document

from shifa.specialty.pediatrics import completed_months, load_milestones, milestone_status


class MilestoneChecklist(Document):
	@property
	def age_months(self):
		dob = frappe.db.get_value("Patient", self.patient, "dob") if self.patient else None
		return completed_months(dob) if dob else 0

	def update_status(self):
		age = self.age_months
		for row in self.milestones:
			row.status = milestone_status(row, age)
		self.delayed_count = len([row for row in self.milestones if row.status == "Delayed - Refer"])

	def validate(self):
		if not self.milestones:
			load_milestones(self)
		self.update_status()

	def onload(self):
		# the status moves on with the child's age between saves
		self.update_status()
