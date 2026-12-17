"""A diet order on an admission by the doctor or nurse. The latest order is the admission's current
diet, which the kitchen's meal sheets use; earlier ones stay as its history, marked replaced."""

import frappe
from frappe import _
from frappe.model.document import Document

from shifa.support.kitchen import IN_HOSPITAL, apply_diet_order


class DietOrder(Document):
	def validate(self):
		if self.is_new() and frappe.db.get_value("Inpatient Record", self.inpatient_record, "status") not in (*IN_HOSPITAL, "Admission Scheduled"):
			frappe.throw(_("{0} is not in hospital.").format(self.inpatient_record))
		if self.companion_meals and self.companion_meals < 0:
			frappe.throw(_("Companion meals cannot be negative."))

	def after_insert(self):
		apply_diet_order(self)
