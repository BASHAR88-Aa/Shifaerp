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
		seen = set()
		for row in self.get("service_shares") or []:
			if not 0 <= flt(row.patient_share_percentage) <= 100:
				frappe.throw(_("Row {0}: Patient Share % must be between 0 and 100").format(row.idx))
			if row.service_type in seen:
				frappe.throw(_("Row {0}: {1} is listed twice").format(row.idx, _(row.service_type)))
			seen.add(row.service_type)

	def service_rule(self, service_type):
		"""(patient share %, requires approval) for a service type; the contract-wide share when the
		type has no row of its own."""
		for row in self.get("service_shares") or []:
			if row.service_type == service_type:
				return flt(row.patient_share_percentage), bool(row.requires_approval)
		return flt(self.patient_share_percentage), False

	def item_requires_approval(self, item_code, item_group):
		"""Listed itself, or under a listed item group (sub-groups included)."""
		groups = None
		for row in self.get("approval_items") or []:
			if row.applies_to == "Item" and row.item and row.item == item_code:
				return True
			if row.applies_to == "Item Group" and row.item_group and item_group:
				if groups is None:
					from frappe.utils.nestedset import get_ancestors_of

					groups = {item_group, *get_ancestors_of("Item Group", item_group)}
				if row.item_group in groups:
					return True
		return False

	def is_active_on(self, date):
		date = getdate(date)
		return bool(
			self.enabled
			and (not self.valid_from or getdate(self.valid_from) <= date)
			and (not self.valid_to or date <= getdate(self.valid_to))
		)
