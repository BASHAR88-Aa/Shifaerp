import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate


class PayerContract(Document):
	def validate(self):
		for field in ("discount_percentage", "patient_share_percentage"):
			if not 0 <= flt(self.get(field)) <= 100:
				frappe.throw(_("{0} must be between 0 and 100").format(_(self.meta.get_label(field))))
		if self.valid_from and self.valid_to and getdate(self.valid_to) < getdate(self.valid_from):
			frappe.throw(_("Valid To cannot be before Valid From"))

	def is_active_on(self, date):
		date = getdate(date)
		return bool(
			self.enabled
			and (not self.valid_from or getdate(self.valid_from) <= date)
			and (not self.valid_to or date <= getdate(self.valid_to))
		)
