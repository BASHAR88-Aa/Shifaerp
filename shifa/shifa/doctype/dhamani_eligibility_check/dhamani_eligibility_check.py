import frappe
from frappe import _
from frappe.model.document import Document

from shifa.connect.dhamani import ELIGIBLE, MANUAL


class DhamaniEligibilityCheck(Document):
	def validate(self):
		# The portal's reference is the proof of eligibility on the claim, so a hand-checked
		# "Eligible" needs it.
		if self.method == MANUAL and self.result == ELIGIBLE and not (self.reference or "").strip():
			frappe.throw(_("Enter the verification reference shown by the Dhamani portal."))
		self.checked_by = self.checked_by or frappe.session.user

	def on_update(self):
		# A beneficiary number typed here is kept on the patient's file when it had none.
		if self.beneficiary_number and not frappe.db.get_value("Patient", self.patient, "shifa_dhamani_beneficiary"):
			frappe.db.set_value("Patient", self.patient, "shifa_dhamani_beneficiary", self.beneficiary_number)
