"""One weighing and measuring of a child: age in months, BMI, the WHO z-scores for weight, length or
height and head circumference, and the growth problems they show (shifa.specialty.pediatrics)."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate, today

from shifa.specialty.pediatrics import growth_charts, measure


class GrowthMeasurement(Document):
	def validate(self):
		patient = frappe.db.get_value("Patient", self.patient, ["sex", "dob"], as_dict=True)
		self.sex, self.dob = patient.sex, patient.dob
		if getdate(self.measurement_date) > getdate(today()):
			frappe.throw(_("The measurement date cannot be in the future"))
		if self.dob and getdate(self.measurement_date) < getdate(self.dob):
			frappe.throw(_("The measurement date is before the date of birth"))
		if not 0 <= flt(self.weight) <= 250 or not 0 <= flt(self.height) <= 250 or not 0 <= flt(self.head_circumference) <= 70:
			frappe.throw(_("Please check the measurement values."))
		measure(self)

	def onload(self):
		if not self.is_new() and self.sex in ("Male", "Female") and self.dob:
			self.set_onload("growth_charts", growth_charts(self.patient)["charts"])
