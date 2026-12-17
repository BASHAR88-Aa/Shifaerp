"""One dose of a vaccine for a patient: planned from the immunization schedule, given (with the
batch, its expiry, the route and site and who gave it), not given, or given elsewhere; and any
adverse event following it (AEFI)."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate, today

from shifa.specialty.vaccination import OPEN


class Vaccination(Document):
	def validate(self):
		if not self.company:
			self.company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value(
				"Global Defaults", "default_company"
			)
		if not self.route or not self.site:
			route, site = frappe.db.get_value("Vaccine", self.vaccine, ["route", "default_site"])
			self.route = self.route or route
			self.site = self.site or site
		if self.given_date and self.expiry_date and getdate(self.expiry_date) < getdate(self.given_date):
			frappe.throw(_("The vaccine batch was expired on the date it was given."))
		if self.status in OPEN:
			self.status = "Overdue" if self.due_date and getdate(self.due_date) < getdate(today()) else "Scheduled"
		if self.status == "Given" and not self.given_date:
			self.given_date = today()
		if self.has_value_changed("status") and self.status != "Given" and self.invoiced:
			frappe.throw(_("This dose is already billed"))

	@frappe.whitelist()
	def give(self, batch_no: str | None = None, expiry_date: str | None = None, site: str | None = None,
			given_date: str | None = None, encounter: str | None = None, given_elsewhere: int = 0):
		"""Record the dose as given now (or on the date given) by the current user."""
		self.check_permission("write")
		if self.status == "Given":
			frappe.throw(_("This dose is already given"))
		self.update(
			{
				"batch_no": batch_no or self.batch_no,
				"expiry_date": expiry_date or self.expiry_date,
				"site": site or self.site,
				"given_date": given_date or today(),
				"encounter": encounter or self.encounter,
				"given_elsewhere": int(given_elsewhere or 0),
			}
		)
		if not self.batch_no and not self.is_supplement and not self.given_elsewhere:
			frappe.throw(_("Please enter the batch / lot number of {0} before giving it.").format(self.vaccine))
		self.status = "Given"
		self.given_by = frappe.session.user
		self.save()

	@frappe.whitelist()
	def not_given(self):
		self.check_permission("write")
		if self.status == "Given":
			frappe.throw(_("This dose is already given"))
		self.status = "Not Given"
		self.save()

	@frappe.whitelist()
	def reset(self):
		"""Back to planned, unless the dose is billed."""
		self.check_permission("write")
		if self.invoiced:
			frappe.throw(_("This dose is already billed"))
		self.update({"status": "Scheduled", "given_date": None, "given_by": None, "given_elsewhere": 0})
		self.save()
