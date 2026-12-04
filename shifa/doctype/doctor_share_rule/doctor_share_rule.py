import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class DoctorShareRule(Document):
	def validate(self):
		if self.applies_to != "Item Group":
			self.item_group = None
		if self.applies_to != "Item":
			self.item = None
		if flt(self.share_value) < 0:
			frappe.throw(_("Share Value cannot be negative"))
		if self.share_type == "Percentage" and flt(self.share_value) > 100:
			frappe.throw(_("A percentage share cannot be more than 100"))
		self.validate_duplicate()

	def validate_duplicate(self):
		duplicate = frappe.db.exists(
			"Doctor Share Rule",
			{
				"practitioner": self.practitioner,
				"applies_to": self.applies_to,
				"item_group": self.item_group,
				"item": self.item,
				"enabled": 1,
				"name": ("!=", self.name),
			},
		)
		if self.enabled and duplicate:
			frappe.throw(_("An enabled rule for the same doctor and service already exists: {0}").format(duplicate))


def get_rules(practitioners=None):
	"""{practitioner: {"item": {code: rule}, "item_group": {group: rule}, "all": rule}}"""
	filters = {"enabled": 1}
	if practitioners:
		filters["practitioner"] = ("in", list(practitioners))
	rules = {}
	for rule in frappe.get_all(
		"Doctor Share Rule",
		filters=filters,
		fields=["name", "practitioner", "applies_to", "item_group", "item", "share_type", "share_value"],
	):
		bucket = rules.setdefault(rule.practitioner, {"item": {}, "item_group": {}, "all": None})
		if rule.applies_to == "Item":
			bucket["item"][rule.item] = rule
		elif rule.applies_to == "Item Group":
			bucket["item_group"][rule.item_group] = rule
		else:
			bucket["all"] = rule
	return rules


def match_rule(rules, practitioner, item_code, item_group):
	"""Most specific rule wins: item, then item group, then all services."""
	bucket = rules.get(practitioner)
	if not bucket:
		return None
	return bucket["item"].get(item_code) or bucket["item_group"].get(item_group) or bucket["all"]


def compute_share(rule, net_amount, qty):
	if not rule:
		return 0.0
	if rule.share_type == "Fixed Amount":
		return flt(rule.share_value) * flt(qty)
	return flt(net_amount) * flt(rule.share_value) / 100
