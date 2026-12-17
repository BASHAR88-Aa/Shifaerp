"""A dental treatment plan: procedures per tooth with the price, a discount and the estimate; the
procedures are done one visit at a time, the chart follows, and each one done is billed through
"Get Items From > Healthcare Services"."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, today

from shifa.specialty.dental import clean_surfaces, net_amount, record_condition, to_list


class DentalTreatmentPlan(Document):
	def validate(self):
		if not self.company:
			self.company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value(
				"Global Defaults", "default_company"
			)
		self.check_billed_lines()
		from shifa.surgery.charges import selling_rate

		for row in self.items:
			row.surfaces = clean_surfaces(row.surfaces)
			if not row.item and row.procedure:
				row.item = frappe.db.get_value("Dental Procedure", row.procedure, "item")
			if not flt(row.rate) and row.item:
				row.rate = selling_rate(row.item)
			if not 0 <= flt(row.discount_percentage) <= 100:
				frappe.throw(_("Row {0}: the discount must be between 0 and 100%.").format(row.idx))
			row.amount = net_amount(row.rate, row.discount_percentage)
		self.set_totals()
		self.set_status()

	def check_billed_lines(self):
		"""A procedure already billed keeps its price and stays done."""
		if self.is_new():
			return
		before = {row.name: row for row in self.get_doc_before_save().items} if self.get_doc_before_save() else {}
		current = {row.name for row in self.items}
		for name, old in before.items():
			if not old.invoiced:
				continue
			row = next((r for r in self.items if r.name == name), None)
			if name not in current or row.status != "Done" or flt(row.rate) != flt(old.rate) or flt(
				row.discount_percentage
			) != flt(old.discount_percentage):
				frappe.throw(_("{0} on tooth {1} is already billed and cannot be changed.").format(old.procedure, old.tooth or "-"))

	def set_totals(self):
		live = [row for row in self.items if row.status != "Cancelled"]
		self.total_estimate = sum(flt(row.amount) for row in live)
		self.total_done = sum(flt(row.amount) for row in live if row.status == "Done")
		self.total_remaining = sum(flt(row.amount) for row in live if row.status == "Planned")

	def set_status(self):
		if self.status == "Cancelled":
			return
		done = any(row.status == "Done" for row in self.items)
		planned = any(row.status == "Planned" for row in self.items)
		if done and not planned:
			self.status = "Completed"
		elif done:
			self.status = "In Progress"
		elif self.status not in ("Proposed", "Accepted"):
			self.status = "Accepted"

	def rows(self, names):
		names = to_list(names)
		rows = [row for row in self.items if row.name in names] if names else []
		if not rows:
			frappe.throw(_("Please select the procedures."))
		return rows

	@frappe.whitelist()
	def accept(self):
		"""The patient agreed to the plan and its estimate."""
		self.check_permission("write")
		if self.status == "Proposed":
			self.status = "Accepted"
			self.save()

	@frappe.whitelist()
	def mark_done(self, rows: list | str, encounter: str | None = None):
		"""The selected planned procedures were done (on this visit): each one goes on the dental
		chart as the condition the tooth becomes."""
		self.check_permission("write")
		if self.status == "Cancelled":
			frappe.throw(_("This treatment plan is cancelled."))
		encounter = encounter or self.encounter
		practitioner = (frappe.db.get_value("Patient Encounter", encounter, "practitioner") if encounter else None) or self.practitioner
		done = []
		for row in self.rows(rows):
			if row.status != "Planned":
				continue
			row.update({"status": "Done", "done_date": today(), "encounter": encounter or row.encounter,
						"practitioner": row.practitioner or practitioner})
			done.append(row)
		self.save()
		for row in done:
			if row.tooth and row.result_condition:
				record_condition(self.patient, row.tooth, row.result_condition, row.surfaces, row.encounter, row.procedure)
		return len(done)

	@frappe.whitelist()
	def cancel_procedures(self, rows: list | str):
		self.check_permission("write")
		for row in self.rows(rows):
			if row.invoiced:
				frappe.throw(_("An invoiced procedure cannot be cancelled."))
			row.status = "Cancelled"
		self.save()

	@frappe.whitelist()
	def reset_procedures(self, rows: list | str):
		"""Back to planned, unless billed."""
		self.check_permission("write")
		for row in self.rows(rows):
			if row.invoiced:
				frappe.throw(_("An invoiced procedure cannot be cancelled."))
			row.update({"status": "Planned", "done_date": None})
		if self.status == "Cancelled":
			self.status = "Accepted"
		self.save()

	@frappe.whitelist()
	def cancel_plan(self):
		self.check_permission("write")
		if any(row.invoiced for row in self.items):
			frappe.throw(_("Some procedures of this plan are already billed."))
		for row in self.items:
			if row.status == "Planned":
				row.status = "Cancelled"
		self.status = "Cancelled"
		self.save()
