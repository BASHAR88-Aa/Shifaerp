import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt

from shifa.setup.outpatient import _ensure_service_item


class SurgeryPackage(Document):
	def validate(self):
		if flt(self.price) <= 0:
			frappe.throw(_("Package Price must be more than zero"))
		if cint(self.included_days) < 0:
			frappe.throw(_("Days Included cannot be negative"))
		if not self.item:
			# the package is billed as one line, under its own name
			name = self.package_name.strip()
			self.item = name if name.startswith("باكج") else f"باكج {name}"
			_ensure_service_item(self.item)
