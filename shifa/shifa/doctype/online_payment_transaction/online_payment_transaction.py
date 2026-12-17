from frappe.model.document import Document
from frappe.utils import now_datetime


class OnlinePaymentTransaction(Document):
	def before_insert(self):
		from shifa.connect.payments import link_of, new_reference, new_token

		self.access_token = new_token()
		self.external_reference = new_reference()
		self.payment_url = link_of(self)

	def add_log(self, line):
		stamp = now_datetime().strftime("%Y-%m-%d %H:%M:%S")
		self.event_log = ((self.event_log or "") + f"{stamp}  {line}\n")[-20000:]
