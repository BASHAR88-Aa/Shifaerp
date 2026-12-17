import re

import frappe
from frappe import _
from frappe.model.document import Document


class LabAnalyzer(Document):
	def validate(self):
		if not re.fullmatch(r"[A-Za-z0-9_-]+", self.analyzer_code or ""):
			frappe.throw(_("The analyzer code may have only letters, digits, - and _."))
		seen = set()
		for row in self.mappings:
			code = (row.analyzer_code or "").strip().upper()
			if code in seen:
				frappe.throw(_("Row {0}: analyzer code {1} is mapped twice").format(row.idx, frappe.bold(row.analyzer_code)))
			seen.add(code)
			if bool(row.lab_test_template) == bool(row.observation_template):
				frappe.throw(_("Row {0}: choose a Lab Test Template or an Observation Template").format(row.idx))
			if row.conversion_factor is None or row.conversion_factor == 0:
				row.conversion_factor = 1

	def mapping_for(self, code):
		code = (code or "").strip().upper()
		return next((row for row in self.mappings if (row.analyzer_code or "").strip().upper() == code), None)
