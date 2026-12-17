"""An ambulance: call sign, type (BLS, ALS, patient transport), driver and crew, odometer and status.
It cannot go to maintenance or back to available while it is on a trip."""

import frappe
from frappe import _
from frappe.model.document import Document

from shifa.support.ambulance import ACTIVE


class Ambulance(Document):
	def validate(self):
		if self.has_value_changed("status") and not self.is_new() and self.status != "On Mission" and self.current_trip():
			frappe.throw(_("The ambulance is still on a trip ({0}).").format(self.current_trip()), title=_("Ambulance Busy"))

	def current_trip(self):
		return frappe.db.get_value("Ambulance Trip", {"ambulance": self.name, "status": ("in", ACTIVE)})

	@frappe.whitelist()
	def set_status(self, status: str):
		self.check_permission("write")
		self.status = status
		self.save()
		return self.status
