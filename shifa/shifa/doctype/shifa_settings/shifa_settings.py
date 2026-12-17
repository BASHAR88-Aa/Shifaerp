import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, nowdate


class ShifaSettings(Document):
	def onload(self):
		# Stock Settings holds the real switch; show what it says now, even if someone changed it there.
		self.allow_negative_stock = get_allow_negative_stock()

	def validate(self):
		if self.base_currency == self.foreign_currency:
			frappe.throw(_("Base Currency and Foreign Currency must be different"))
		if self.exchange_rate is not None and flt(self.exchange_rate) < 0:
			frappe.throw(_("Exchange rate cannot be negative"))
		if self.get("dicom_uid_root"):
			from shifa.connect.hl7 import valid_uid_root

			self.dicom_uid_root = self.dicom_uid_root.strip().rstrip(".")
			if not valid_uid_root(self.dicom_uid_root):
				frappe.throw(_("The DICOM UID root must be numbers separated by dots (no leading zeros), 40 characters at most."))

	def on_update(self):
		before = self.get_doc_before_save()
		if not before or cint(before.allow_negative_stock) != cint(self.allow_negative_stock):
			set_allow_negative_stock(self.allow_negative_stock)
		if flt(self.exchange_rate) > 0:
			set_daily_exchange_rate(self.foreign_currency, self.base_currency, self.exchange_rate)
			self.db_set("rate_date", nowdate(), update_modified=False)


def get_allow_negative_stock():
	return cint(frappe.db.get_single_value("Stock Settings", "allow_negative_stock"))


def set_allow_negative_stock(allow):
	"""Turn selling below zero stock on or off for the whole hospital, through ERPNext's Stock Settings."""
	allow = cint(allow)
	if get_allow_negative_stock() == allow:
		return
	stock_settings = frappe.get_single("Stock Settings")
	stock_settings.allow_negative_stock = allow
	stock_settings.flags.ignore_mandatory = True
	stock_settings.save(ignore_permissions=True)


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
	settings.allow_negative_stock = get_allow_negative_stock()
	settings.exchange_rate = flt(rate)
	settings.save()
	return settings.rate_date
