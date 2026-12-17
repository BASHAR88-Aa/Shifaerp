import frappe
from frappe.model.document import Document

from shifa.connect.whatsapp import normalize_phone


class WhatsAppMessage(Document):
	def validate(self):
		# a message written by hand from the desk goes to the patient's number in WhatsApp's form
		if self.patient and not self.mobile:
			self.mobile = frappe.db.get_value("Patient", self.patient, "mobile")
		self.mobile = normalize_phone(self.mobile)
