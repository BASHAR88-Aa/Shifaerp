import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, nowdate


class ShifaSettings(Document):
	def validate(self):
		if self.base_currency == self.foreign_currency:
			frappe.throw(_("Base Currency and Foreign Currency must be different"))
		if self.exchange_rate is not None and flt(self.exchange_rate) < 0:
			frappe.throw(_("Exchange rate cannot be negative"))

	def on_update(self):
		if flt(self.exchange_rate) > 0:
			set_daily_exchange_rate(self.foreign_currency, self.base_currency, self.exchange_rate)
			self.db_set("rate_date", nowdate(), update_modified=False)


def set_daily_exchange_rate(from_currency, to_currency, rate, date=None):
	"""Store today's rate in both directions so ERPNext picks it up on any document."""
	date = date or nowdate()
	rate = flt(rate)
	_upsert_exchange(from_currency, to_currency, rate, date)
	_upsert_exchange(to_currency, from_currency, 1 / rate, date)


def _upsert_exchange(from_currency, to_currency, rate, date):
	filters = {"date": date, "from_currency": from_currency, "to_currency": to_currency}
	name = frappe.db.get_value("Currency Exchange", filters)
	doc = frappe.get_doc("Currency Exchange", name) if name else frappe.new_doc("Currency Exchange")
	doc.update(filters)
	doc.exchange_rate = rate
	doc.for_buying = 1
	doc.for_selling = 1
	doc.save(ignore_permissions=True)


@frappe.whitelist()
def update_exchange_rate(rate):
	"""Quick entry point for the daily rate, e.g. from a dashboard button."""
	frappe.only_for(("System Manager", "Accounts Manager"))
	settings = frappe.get_single("Shifa Settings")
	settings.exchange_rate = flt(rate)
	settings.save()
	return settings.rate_date
