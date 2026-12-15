import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt, nowdate


class TestShifaSettings(IntegrationTestCase):
	def test_saving_rate_creates_both_directions(self):
		settings = frappe.get_single("Shifa Settings")
		settings.base_currency = "IQD"
		settings.foreign_currency = "USD"
		settings.exchange_rate = 1500
		settings.save()

		usd_to_iqd = frappe.db.get_value(
			"Currency Exchange",
			{"date": nowdate(), "from_currency": "USD", "to_currency": "IQD"},
			"exchange_rate",
		)
		iqd_to_usd = frappe.db.get_value(
			"Currency Exchange",
			{"date": nowdate(), "from_currency": "IQD", "to_currency": "USD"},
			"exchange_rate",
		)
		self.assertEqual(flt(usd_to_iqd), 1500)
		self.assertAlmostEqual(flt(iqd_to_usd, 9), 1 / 1500, places=6)
		self.assertEqual(str(frappe.db.get_single_value("Shifa Settings", "rate_date")), nowdate())

	def test_saving_twice_updates_instead_of_duplicating(self):
		settings = frappe.get_single("Shifa Settings")
		settings.exchange_rate = 1480
		settings.save()
		settings.exchange_rate = 1490
		settings.save()

		rows = frappe.get_all(
			"Currency Exchange",
			filters={"date": nowdate(), "from_currency": "USD", "to_currency": "IQD"},
			fields=["exchange_rate"],
		)
		self.assertEqual(len(rows), 1)
		self.assertEqual(flt(rows[0].exchange_rate), 1490)

	def test_same_currency_rejected(self):
		settings = frappe.get_single("Shifa Settings")
		settings.foreign_currency = settings.base_currency
		self.assertRaises(frappe.ValidationError, settings.save)

	def test_negative_stock_switch_follows_stock_settings(self):
		from shifa.shifa.doctype.shifa_settings.shifa_settings import get_allow_negative_stock

		original = get_allow_negative_stock()
		try:
			settings = frappe.get_single("Shifa Settings")
			settings.allow_negative_stock = 1
			settings.save()
			self.assertEqual(get_allow_negative_stock(), 1)

			settings.allow_negative_stock = 0
			settings.save()
			self.assertEqual(get_allow_negative_stock(), 0)
		finally:
			frappe.db.set_single_value("Stock Settings", "allow_negative_stock", original)

	def test_negative_stock_shows_stock_settings_value(self):
		from shifa.shifa.doctype.shifa_settings.shifa_settings import get_allow_negative_stock

		original = get_allow_negative_stock()
		try:
			frappe.db.set_single_value("Stock Settings", "allow_negative_stock", 1)
			settings = frappe.get_single("Shifa Settings")
			settings.run_method("onload")
			self.assertEqual(settings.allow_negative_stock, 1)
		finally:
			frappe.db.set_single_value("Stock Settings", "allow_negative_stock", original)
