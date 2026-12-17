"""A month of the Health Insurance Authority's claim invoices, checked and sent as one claim."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, get_first_day, get_last_day, getdate

from shifa.connect import dhamani


class DhamaniClaim(Document):
	def validate(self):
		if not frappe.db.get_value("Payer Contract", self.payer_contract, "is_dhamani"):
			frappe.throw(_("Payer Contract {0} is not marked as Dhamani (Health Insurance Authority).").format(frappe.bold(self.payer_contract)))
		if getdate(self.to_date) < getdate(self.from_date):
			frappe.throw(_("To Date cannot be before From Date"))
		seen = set()
		for row in self.invoices:
			if row.sales_invoice in seen:
				frappe.throw(_("Row {0}: invoice {1} is listed twice").format(row.idx, row.sales_invoice))
			seen.add(row.sales_invoice)
		self.invoice_count = len(self.invoices)
		self.total_claimed = flt(sum(flt(r.amount) for r in self.invoices))
		self.total_approved = flt(sum(flt(r.approved_amount) for r in self.invoices))
		self.problems = "\n".join(dhamani.validation_problems(self))
		if self.claim_status in ("Being Prepared", "File Ready") and self.dhamani_reference:
			self.claim_status = "Sent to Dhamani"

	def before_insert(self):
		if not self.from_date:
			self.from_date = get_first_day(getdate())
		if not self.to_date:
			self.to_date = get_last_day(self.from_date)

	@frappe.whitelist()
	def get_invoices(self):
		"""The contract's claim invoices of the period (the Contract Claims report's), not yet in another claim."""
		self.check_permission("write")
		have = {r.sales_invoice for r in self.invoices}
		for name in dhamani.month_invoices(self.payer_contract, self.from_date, self.to_date, self.company, self.name):
			if name not in have:
				self.append("invoices", dhamani.invoice_row(name))
		self.save()
		return len(self.invoices)

	@frappe.whitelist()
	def refresh_invoices(self):
		"""Read the invoices again after the billing office corrected them."""
		self.check_permission("write")
		for row in self.invoices:
			fresh = dhamani.invoice_row(row.sales_invoice)
			for field in ("patient_name", "beneficiary_number", "approval_number", "diagnoses", "amount"):
				row.set(field, fresh[field])
		self.save()

	@frappe.whitelist()
	def make_claim_file(self):
		self.check_permission("write")
		dhamani.make_claim_file(self)
		if self.claim_status == "Being Prepared":
			self.claim_status = "File Ready"
		self.save()

	@frappe.whitelist()
	def send_to_dhamani(self):
		self.check_permission("write")
		dhamani.submit_claim(self)
		self.claim_status = "Sent to Dhamani"
		self.save()

	@frappe.whitelist()
	def fetch_status(self):
		self.check_permission("write")
		dhamani.fetch_status(self)
		if all(r.claim_status != dhamani.PENDING for r in self.invoices):
			self.claim_status = "Answered"
		self.save()
