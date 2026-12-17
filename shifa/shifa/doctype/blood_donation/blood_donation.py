"""A blood donation: pre-donation checks (weight, haemoglobin, blood pressure), the whole blood bag in
quarantine until the five screening tests are done, then Release: a reactive test discards the units
and defers the donor permanently; otherwise the bag is separated into the chosen components (or
kept as whole blood in a single bag), each a Blood Unit with its own shelf life."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from shifa.support.blood_bank import (
	CRYO,
	DEFAULT_VOLUME,
	FFP,
	MIN_HAEMOGLOBIN,
	MIN_WEIGHT,
	PENDING,
	PLATELETS,
	PRBC,
	REACTIVE,
	SCREENING_FIELDS,
	WHOLE,
	ineligibility,
)


class BloodDonation(Document):
	def validate(self):
		if not self.company:
			self.company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value(
				"Global Defaults", "default_company"
			)
		if flt(self.weight) and flt(self.weight) < MIN_WEIGHT:
			frappe.throw(_("The donor must weigh at least {0} kg.").format(MIN_WEIGHT), title=_("Not Fit to Donate"))
		if flt(self.haemoglobin) and flt(self.haemoglobin) < MIN_HAEMOGLOBIN:
			frappe.throw(_("The donor haemoglobin must be at least {0} g/dL.").format(MIN_HAEMOGLOBIN), title=_("Not Fit to Donate"))
		if self.is_new():
			donor = frappe.get_doc("Blood Donor", self.donor)
			reason = ineligibility(donor, self.donation_date)
			if reason:
				frappe.throw(_("{0} is not eligible to donate now. {1}").format(donor.donor_name, reason), title=_("Not Eligible"))

	def after_insert(self):
		self.make_unit(WHOLE, self.volume or DEFAULT_VOLUME[WHOLE], "Quarantine")
		self.update_donor()

	def on_update(self):
		if self.has_value_changed("status") and not self.is_new():
			self.update_donor()

	def update_donor(self):
		donor = frappe.get_doc("Blood Donor", self.donor)
		if self.blood_group and donor.blood_group != self.blood_group and self.status == "Released for Use":
			donor.blood_group = self.blood_group
		donor.save(ignore_permissions=True)

	def make_unit(self, component, volume, status):
		return frappe.get_doc(
			{
				"doctype": "Blood Unit",
				"blood_donation": self.name,
				"blood_group": self.blood_group,
				"component": component,
				"volume": volume,
				"collection_date": self.donation_date,
				"status": status,
				"company": self.company,
			}
		).insert(ignore_permissions=True)

	def units(self, statuses=None):
		filters = {"blood_donation": self.name}
		if statuses:
			filters["status"] = ("in", statuses)
		return frappe.get_all("Blood Unit", filters=filters, pluck="name")

	@frappe.whitelist()
	def release(self):
		"""Screening done: discard on any reactive test, otherwise separate into components."""
		self.check_permission("write")
		if self.status != "Collected":
			frappe.throw(_("Donation {0} is already {1}.").format(self.name, _(self.status)))
		if not self.blood_group:
			frappe.throw(_("Please enter the blood group of donation {0}.").format(self.name))
		results = [self.get(field) for field in SCREENING_FIELDS]
		if PENDING in results:
			frappe.throw(_("All screening tests of {0} must be completed first.").format(self.name), title=_("Screening Not Complete"))
		if REACTIVE in results:
			reason = _("Reactive screening test")
			self.discard(reason)
			frappe.get_doc("Blood Donor", self.donor).defer(reason, permanent=True, donation=self.name)
			return self.status
		self.separate()
		self.status = "Released for Use"
		self.save()
		return self.status

	def separate(self):
		whole = self.units(["Quarantine"])
		components = [
			component
			for component, wanted in ((PRBC, self.produce_prbc), (FFP, self.produce_ffp), (PLATELETS, self.produce_platelets), (CRYO, self.produce_cryo))
			if wanted
		]
		if self.bag_type == "Single Bag" or not components:
			for name in whole:
				frappe.db.set_value("Blood Unit", name, "status", "Available")
			return
		for name in whole:
			frappe.db.set_value("Blood Unit", name, {"status": "Discarded", "discard_reason": _("Separated into components")})
		for component in components:
			self.make_unit(component, DEFAULT_VOLUME[component], "Available")

	def discard(self, reason):
		for name in self.units(["Quarantine", "Available"]):
			frappe.db.set_value("Blood Unit", name, {"status": "Discarded", "discard_reason": reason})
		self.status = "Discarded"
		self.discard_reason = reason
		self.save()

	@frappe.whitelist()
	def cancel_donation(self):
		self.check_permission("write")
		if self.status != "Collected":
			frappe.throw(_("Only a donation still in quarantine can be cancelled."))
		for name in self.units(["Quarantine"]):
			frappe.db.set_value("Blood Unit", name, {"status": "Discarded", "discard_reason": _("Donation cancelled")})
		self.status = "Cancelled"
		self.save()
