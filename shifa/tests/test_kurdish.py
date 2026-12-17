import frappe
from frappe.tests import IntegrationTestCase
from frappe.translate import get_all_translations, get_parent_language
from frappe.utils.jinja_globals import is_rtl

from shifa.kurdish import KURDISH, setup_kurdish


class TestKurdish(IntegrationTestCase):
	def setUp(self):
		self.lang = frappe.local.lang

	def tearDown(self):
		frappe.local.lang = self.lang

	def test_kurdish_falls_back_to_arabic(self):
		self.assertEqual(get_parent_language(KURDISH), "ar")
		self.assertEqual(get_parent_language("es-GT"), "es")
		self.assertIsNone(get_parent_language("ar"))

		frappe.cache.delete_value("translation_assets")
		kurdish = get_all_translations(KURDISH)
		arabic = get_all_translations("ar")
		# Shifa's own phrase in Sorani
		self.assertEqual(kurdish["Shifa"], "شیفا")
		# a phrase only Frappe translates comes in Arabic, not English
		phrase = "(Mandatory)"
		self.assertTrue(arabic.get(phrase))
		self.assertEqual(kurdish.get(phrase), arabic.get(phrase))

	def test_kurdish_is_right_to_left(self):
		frappe.local.lang = KURDISH
		self.assertTrue(is_rtl())
		frappe.local.lang = "en"
		self.assertFalse(is_rtl())

	def test_language_can_be_picked(self):
		setup_kurdish()
		setup_kurdish()
		self.assertEqual(frappe.db.get_value("Language", KURDISH, "enabled"), 1)
