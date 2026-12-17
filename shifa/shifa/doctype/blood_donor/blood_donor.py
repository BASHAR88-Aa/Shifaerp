"""A blood donor: the donations, the next date they may donate (3 months after the last donation for
men, 4 months for women), and their deferrals, temporary or permanent."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate

from shifa.support.blood_bank import ineligibility, next_eligible_date


class BloodDonor(Document):
	def validate(self):
		self.set_donation_stats()
		self.set_deferral()

	@property
	def eligible(self):
		return 0 if self.is_new() or ineligibility(self) else 1

	@property
	def not_eligible_reason(self):
		return None if self.is_new() else ineligibility(self)

	def set_donation_stats(self):
		dates = (
			frappe.get_all(
				"Blood Donation",
				filters={"donor": self.name, "status": ("!=", "Cancelled")},
				pluck="donation_date",
				order_by="donation_date desc",
			)
			if not self.is_new()
			else []
		)
		self.donation_count = len(dates)
		self.last_donation_date = dates[0] if dates else None
		self.next_eligible_date = next_eligible_date(self.last_donation_date, self.gender)

	def set_deferral(self):
		rows = sorted(self.deferrals, key=lambda r: getdate(r.deferral_date or "1900-01-01"))
		self.permanently_deferred = 1 if any(r.permanent for r in rows) else 0
		until = [getdate(r.deferred_until) for r in rows if r.deferred_until and not r.permanent]
		self.deferred_until = max(until) if until else None
		permanent = [r for r in rows if r.permanent]
		latest = (permanent or rows or [None])[-1]
		self.deferral_reason = latest.reason if latest else None

	def defer(self, reason, until=None, permanent=False, donation=None):
		self.append(
			"deferrals",
			{"reason": reason, "deferred_until": until, "permanent": 1 if permanent else 0, "blood_donation": donation},
		)
		self.save(ignore_permissions=True)

	@frappe.whitelist()
	def new_donation(self):
		frappe.has_permission("Blood Donation", "create", throw=True)
		reason = ineligibility(self)
		if reason:
			frappe.throw(_("{0} is not eligible to donate now. {1}").format(self.donor_name, reason), title=_("Not Eligible"))
		return {"donor": self.name, "blood_group": self.blood_group}
