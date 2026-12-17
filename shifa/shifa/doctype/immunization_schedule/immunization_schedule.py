"""An immunization schedule: its doses by vaccine and age. One schedule is the default for children
(the Iraqi EPI schedule is set up; check it against the latest Ministry of Health circular)."""

import frappe
from frappe import _
from frappe.model.document import Document

from shifa.specialty.vaccination import age_days


class ImmunizationSchedule(Document):
	def validate(self):
		for dose in self.doses:
			dose.age_days = age_days(dose.age_value, dose.age_unit)
		self.doses.sort(key=lambda d: (d.age_days, d.idx))
		for i, dose in enumerate(self.doses, 1):
			dose.idx = i
		if self.is_default and self.disabled:
			frappe.throw(_("A disabled schedule cannot be the default"))

	def on_update(self):
		if self.is_default:
			frappe.db.set_value(
				"Immunization Schedule", {"is_default": 1, "name": ("!=", self.name)}, "is_default", 0, update_modified=False
			)
