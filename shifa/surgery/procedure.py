"""Clinical Procedure with the operation's charges added when it is completed, and the WHO
surgical safety checklist checked before an operation is started and completed."""

import frappe
from healthcare.healthcare.doctype.clinical_procedure.clinical_procedure import ClinicalProcedure

from shifa.surgery.charges import add_operation_charges
from shifa.surgery.checklist import SIGN_IN, SIGN_OUT, TIME_OUT, require, save_ticks, set_progress


class ShifaClinicalProcedure(ClinicalProcedure):
	def validate(self):
		super().validate()
		set_progress(self)

	def before_update_after_submit(self):
		set_progress(self)

	@frappe.whitelist(methods=["POST"])
	def start_procedure(self, answers: dict | None = None):
		self.check_permission("write")
		save_ticks(self)
		require(self, SIGN_IN, TIME_OUT)
		return super().start_procedure(answers)

	@frappe.whitelist()
	def complete_procedure(self):
		self.check_permission("write")
		save_ticks(self)
		require(self, SIGN_OUT)
		stock_entry = super().complete_procedure()
		add_operation_charges(self)
		return stock_entry
