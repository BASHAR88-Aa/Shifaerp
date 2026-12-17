"""The patient's dental chart (one per patient, FDI numbering): a condition per tooth and surface,
the latest one shown on the chart, with the teeth that have treatment planned."""

import frappe
from frappe.model.document import Document
from frappe.utils import getdate

from shifa.specialty.dental import chart_meta, clean_surfaces, default_dentition, is_primary


class DentalChart(Document):
	def onload(self):
		self.set_onload("chart", chart_meta(self.patient))

	def validate(self):
		if not self.dentition:
			self.dentition = default_dentition(self.dob)
		for row in self.conditions:
			row.surfaces = clean_surfaces(row.surfaces)
		if self.dentition == "Permanent Teeth" and any(is_primary(row.tooth) for row in self.conditions):
			self.dentition = "Mixed Dentition"
		dates = [getdate(row.date) for row in self.conditions if row.date]
		self.last_visit = max(dates) if dates else None
