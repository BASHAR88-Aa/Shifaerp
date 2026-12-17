"""A blood unit (bag): from a hospital donation or received from the National Blood Transfusion
Centre, with its expiry from the component's shelf life, reserved for a blood request, issued,
transfused (with any reaction), returned to stock, expired or discarded."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import date_diff, getdate, now_datetime, today

from shifa.support.blood_bank import expiry_date


class BloodUnit(Document):
	def validate(self):
		if not self.company:
			self.company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value(
				"Global Defaults", "default_company"
			)
		self.source = "Hospital Donation" if self.blood_donation else "National Blood Transfusion Centre"
		if not self.expiry_date or self.has_value_changed("collection_date") or self.has_value_changed("component"):
			self.expiry_date = expiry_date(self.collection_date, self.component)
		if self.invoiced and self.has_value_changed("status") and self.status not in ("Issued Out", "Transfused"):
			frappe.throw(_("Unit {0} is already billed.").format(self.name))

	@property
	def days_to_expiry(self):
		return date_diff(self.expiry_date, today()) if self.expiry_date else 0

	@frappe.whitelist()
	def mark_transfused(self, reaction: str | None = None, reaction_notes: str | None = None):
		"""The nurse finished the transfusion; a reaction is noted on the blood request."""
		self.check_permission("write")
		if self.status != "Issued Out":
			frappe.throw(_("Unit {0} has not been issued.").format(self.name))
		self.status = "Transfused"
		if reaction:
			self.reaction = reaction
		if reaction_notes:
			self.reaction_notes = reaction_notes
		self.transfusion_end = self.transfusion_end or now_datetime()
		self.save()
		if self.blood_request:
			request = frappe.get_doc("Blood Request", self.blood_request)
			if self.reaction and self.reaction != "No Reaction":
				request.add_comment(
					"Comment",
					_("Transfusion reaction on unit {0}: {1}. {2}").format(self.name, _(self.reaction), self.reaction_notes or ""),
				)
			request.check_done()
		return self.status

	@frappe.whitelist()
	def return_to_stock(self):
		"""An unused reserved or issued unit comes back to the bank's shelf."""
		self.check_permission("write")
		if self.status not in ("Reserved", "Issued Out"):
			frappe.throw(_("Only a reserved or issued unit can be returned."))
		if self.invoiced:
			frappe.throw(_("Unit {0} is already billed.").format(self.name))
		request = self.blood_request
		self.update({"status": "Available", "blood_request": None, "patient": None, "patient_name": None, "issued_on": None})
		self.save()
		if request:
			frappe.get_doc("Blood Request", request).release_unit_lines([self.name])
		return self.status

	@frappe.whitelist()
	def discard(self, reason: str):
		self.check_permission("write")
		if self.status in ("Issued Out", "Transfused"):
			frappe.throw(_("An issued unit cannot be discarded; return it first."))
		self.update({"status": "Discarded", "discard_reason": reason, "blood_request": None, "patient": None, "patient_name": None})
		self.save()
		return self.status

	def is_usable(self):
		return self.status == "Available" and self.expiry_date and getdate(self.expiry_date) >= getdate(today())
