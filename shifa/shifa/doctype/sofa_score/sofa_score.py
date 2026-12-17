"""A daily SOFA score: the six organ systems scored from their worst values of the day, as in
Vincent et al. (1996). Respiration 3 and 4 need mechanical ventilation."""

import frappe
from frappe.model.document import Document

from shifa.inpatient.icu import sofa_scores


class SOFAScore(Document):
	def validate(self):
		if self.is_new():
			self.assessed_by = frappe.session.user
		self.update(sofa_scores(self.as_dict()))
