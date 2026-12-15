"""The nurse who gives a ward patient their dose submits an Inpatient Medication Entry, and that
moves the medicine out of the ward store with a Stock Entry. Nurses have no stock roles, so that
Stock Entry was refused; it is part of the dose they are allowed to give, so it is made for them."""

import frappe
from healthcare.healthcare.doctype.healthcare_service_unit.healthcare_service_unit import (
	manages_medication_stock,
)
from healthcare.healthcare.doctype.inpatient_medication_entry.inpatient_medication_entry import (
	InpatientMedicationEntry,
)
from healthcare.healthcare.doctype.inpatient_medication_entry.medication_stock_entry import (
	MedicationIssue,
	ServiceUnitTransfer,
)


class ShifaInpatientMedicationEntry(InpatientMedicationEntry):
	def process_stock(self):
		if not frappe.db.get_single_value("Stock Settings", "allow_negative_stock"):
			self.check_stock_qty()

		builder = (ServiceUnitTransfer if manages_medication_stock() else MedicationIssue)(self)
		new_stock_entry = builder.new_stock_entry

		def stock_entry_of_this_dose():
			stock_entry = new_stock_entry()
			stock_entry.flags.ignore_permissions = True
			return stock_entry

		builder.new_stock_entry = stock_entry_of_this_dose
		return builder.create()

	def cancel_stock_entries(self):
		for name in frappe.get_all("Stock Entry", {"inpatient_medication_entry": self.name, "docstatus": 1}, pluck="name"):
			stock_entry = frappe.get_doc("Stock Entry", name)
			stock_entry.flags.ignore_permissions = True
			stock_entry.cancel()
