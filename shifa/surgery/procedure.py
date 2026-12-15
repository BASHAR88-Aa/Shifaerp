"""Clinical Procedure with the operation's charges added when it is completed."""

import frappe
from healthcare.healthcare.doctype.clinical_procedure.clinical_procedure import ClinicalProcedure

from shifa.surgery.charges import add_operation_charges


class ShifaClinicalProcedure(ClinicalProcedure):
	@frappe.whitelist()
	def complete_procedure(self):
		stock_entry = super().complete_procedure()
		add_operation_charges(self)
		return stock_entry
