import re

import frappe
from frappe import _
from frappe.model.document import Document


class ImagingModality(Document):
	def validate(self):
		# DICOM AE titles: up to 16 characters, no backslash or control characters
		if self.ae_title:
			self.ae_title = self.ae_title.strip()
			if len(self.ae_title) > 16 or not re.fullmatch(r"[ -\[\]-~]+", self.ae_title):
				frappe.throw(_("The AE title may have up to 16 characters, without a backslash."))
