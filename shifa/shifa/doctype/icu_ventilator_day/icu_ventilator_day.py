"""A day on invasive mechanical ventilation, made from the ICU Flowsheet and billed once
(shifa.inpatient.icu.unbilled_ventilator_days)."""

import frappe
from frappe import _
from frappe.model.document import Document


class ICUVentilatorDay(Document):
	def validate(self):
		self.patient = frappe.db.get_value("Inpatient Record", self.inpatient_record, "patient")
		duplicate = frappe.db.get_value(
			"ICU Ventilator Day",
			{"inpatient_record": self.inpatient_record, "ventilation_date": self.ventilation_date, "name": ("!=", self.name)},
		)
		if duplicate:
			frappe.throw(_("{0} is already counted as a ventilator day ({1})").format(self.ventilation_date, duplicate))

	def on_trash(self):
		if self.invoiced:
			frappe.throw(_("An invoiced ventilator day cannot be deleted"))
