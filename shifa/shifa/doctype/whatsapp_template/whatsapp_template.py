import frappe
from frappe import _
from frappe.model.document import Document

from shifa.connect.whatsapp import render


class WhatsAppTemplate(Document):
	def validate(self):
		try:
			render(self.body, {})
		except (ValueError, IndexError, KeyError):
			frappe.throw(_("The message text has a broken placeholder. Use {patient} {doctor} {date} {reference} {hospital}."))
