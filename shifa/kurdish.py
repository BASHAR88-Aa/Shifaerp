"""Central Kurdish (Sorani), language code "ckb".

Frappe, ERPNext, HRMS and Marley ship no Kurdish, so a Kurdish user would see their screens in
English. Kurdish staff in Iraq read Arabic, so Shifa makes Arabic the parent of Kurdish: Shifa's own
phrases come from locale/ckb.po and everything else falls back to the Arabic translation, the way
Frappe already falls back from "es-GT" to "es". Sorani is written right to left, which Frappe only
knows for ar, he, fa and ps.

Frappe imports both functions by name in several modules (desk, print, PDF), so they are changed in
place (their code object) rather than replaced on the module: every reference sees the change.
"""

import frappe.translate
import frappe.utils.jinja_globals

KURDISH = "ckb"
KURDISH_NAME = "کوردی (سۆرانی)"
PARENT = "ar"
RTL_LANGUAGES = ("ar", "he", "fa", "ps", KURDISH)


def get_parent_language(lang: str) -> str:
	"""If the passed language is a variant, return its parent

	Eg:
	        1. zh-TW -> zh
	        2. sr-BA -> sr
	        3. ckb -> ar (Shifa: Kurdish falls back to Arabic)
	"""
	if lang == "ckb":
		return "ar"
	for sep in ("_", "-"):
		if sep in lang:
			return lang.split(sep)[0]


def is_rtl(rtl=None):
	from frappe import local

	if rtl is None:
		return local.lang in ("ar", "he", "fa", "ps", "ckb")
	return rtl


def patch():
	"""Idempotent; runs when Shifa is imported."""
	for current, new in (
		(frappe.translate.get_parent_language, get_parent_language),
		(frappe.utils.jinja_globals.is_rtl, is_rtl),
	):
		# get_parent_language is wrapped in functools.lru_cache: change the function inside it.
		getattr(current, "__wrapped__", current).__code__ = new.__code__
		if hasattr(current, "cache_clear"):
			current.cache_clear()


def setup_kurdish():
	"""Enable the Kurdish language so users can pick it. Idempotent."""
	import frappe

	if frappe.db.exists("Language", KURDISH):
		frappe.db.set_value("Language", KURDISH, {"enabled": 1, "language_name": KURDISH_NAME})
		return
	frappe.get_doc(
		{"doctype": "Language", "language_code": KURDISH, "language_name": KURDISH_NAME, "enabled": 1}
	).insert(ignore_permissions=True)
