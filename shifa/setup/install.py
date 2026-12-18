"""Iraqi defaults applied when Shifa is installed on a site."""

import frappe

from shifa.accounts.doctor_bills import setup_doctor_bills
from shifa.kurdish import setup_kurdish
from shifa.laboratory.orders import setup_lab_orders
from shifa.overrides.patient_encounter import setup_encounter_fields
from shifa.portal import setup_portal
from shifa.setup.arabic import setup_arabic_lists
from shifa.setup.cashier import setup_cashier
from shifa.setup.clearance import setup_bed_cleaning, setup_clearance
from shifa.setup.clinical_documents import setup_clinical_documents
from shifa.setup.clinical_lists import setup_clinical_lists
from shifa.setup.connect import setup_connections
from shifa.setup.drug_safety import setup_drug_safety
from shifa.setup.emergency import setup_emergency
from shifa.setup.forms import setup_default_views, setup_form_layout, setup_patient_links
from shifa.setup.hr import setup_hr
from shifa.setup.icu import setup_icu
from shifa.setup.integrations import setup_integrations
from shifa.setup.inpatient import setup_inpatient
from shifa.setup.laboratory import setup_laboratory
from shifa.setup.letter_head import setup_letter_head
from shifa.setup.outpatient import setup_outpatient
from shifa.setup.patient_fields import setup_patient_fields
from shifa.setup.pdf import use_system_chromium
from shifa.setup.pharmacy import setup_pharmacy
from shifa.setup.radiology import setup_radiology
from shifa.setup.specialty import setup_specialty_clinics
from shifa.setup.roster import setup_roster
from shifa.setup.staff import setup_staff_profiles
from shifa.setup.stores import setup_hospital_stores
from shifa.setup.support import setup_support_services
from shifa.setup.surgery import setup_surgery
from shifa.setup.usd_cash import setup_usd_cash

BASE_CURRENCY = "IQD"
FOREIGN_CURRENCY = "USD"
COUNTRY = "Iraq"
TIME_ZONE = "Asia/Baghdad"
LANGUAGE = "ar"


def after_install():
	setup_currencies()
	setup_kurdish()
	apply_regional_defaults()
	create_settings()
	setup_patient_fields()
	setup_outpatient()
	setup_pharmacy()
	setup_laboratory()
	setup_inpatient()
	setup_usd_cash()
	setup_hospital_stores()
	setup_hr()
	setup_roster()
	setup_emergency()
	setup_radiology()
	setup_portal()
	setup_staff_profiles()
	setup_encounter_fields()
	setup_lab_orders()
	setup_form_layout()
	setup_patient_links()
	setup_default_views()
	setup_arabic_lists()
	setup_clinical_lists()
	setup_surgery()
	setup_clearance()
	setup_bed_cleaning()
	setup_drug_safety()
	setup_clinical_documents()
	setup_cashier()
	setup_icu()
	setup_doctor_bills()
	setup_specialty_clinics()
	setup_support_services()
	setup_connections()
	setup_integrations()
	use_system_chromium()
	frappe.db.commit()


def after_setup_wizard(args=None):
	"""Create the outpatient masters that need the company and item groups the wizard made.

	The desk is switched back to Arabic even if the wizard was run in English (its default), since
	the hospital works in Arabic; anyone who prefers English can pick it in My Settings."""
	use_arabic()
	use_baghdad_time()
	use_dinar_companies()
	setup_patient_links()
	setup_default_views()
	setup_outpatient()
	setup_pharmacy()
	setup_inpatient()
	setup_usd_cash()
	setup_hospital_stores()
	setup_hr()
	setup_roster()
	setup_emergency()
	setup_radiology()
	setup_arabic_lists()
	setup_letter_head()
	setup_surgery()
	setup_clearance()
	setup_bed_cleaning()
	setup_icu()
	setup_doctor_bills()
	setup_specialty_clinics()
	setup_support_services()
	setup_connections()
	setup_integrations()


def use_arabic():
	"""Arabic as the system language, and for every staff account that is still on English or unset."""
	_set_single_if_field_exists("System Settings", {"language": LANGUAGE})
	frappe.db.set_default("lang", LANGUAGE)
	User = frappe.qb.DocType("User")
	(
		frappe.qb.update(User)
		.set(User.language, LANGUAGE)
		.where(User.user_type == "System User")
		.where(User.language.isnull() | User.language.isin(["", "en"]))
		.run()
	)
	frappe.clear_cache()


# Frappe's own default when a site never got a time zone; no Shifa hospital runs on it.
FALLBACK_TIME_ZONE = "Asia/Kolkata"


def use_baghdad_time():
	"""The setup wizard could leave the system on India's time (its fallback), so every time in the
	hospital was two and a half hours off and forms showed "Asia/Kolkata". Iraq's time instead."""
	current = frappe.db.get_single_value("System Settings", "time_zone")
	if current and current not in (FALLBACK_TIME_ZONE, TIME_ZONE):
		return
	if current != TIME_ZONE:
		_set_single_if_field_exists("System Settings", {"time_zone": TIME_ZONE})
	# Users keep their own time zone, which forms show under every time. A site moved to Baghdad
	# by hand still had its users on India's time, so the appointment's time read "Asia/Kolkata".
	User = frappe.qb.DocType("User")
	frappe.qb.update(User).set(User.time_zone, TIME_ZONE).where(User.time_zone == FALLBACK_TIME_ZONE).run()
	frappe.clear_cache()


def use_dinar_companies():
	"""Iraqi dinars for every company that has no accounting entries yet.

	The setup wizard's currency could end up on the first one in its list (ALL, the Albanian lek),
	so money showed as "L 0.00". A company that has not posted anything is moved to dinars with
	its accounts, price lists and prices; one that has posted is left alone and reported."""
	changed = []
	for company, currency in frappe.get_all("Company", fields=["name", "default_currency"], as_list=True):
		if currency == BASE_CURRENCY:
			continue
		if frappe.db.exists("GL Entry", {"company": company}):
			print(f"Shifa: {company} is in {currency} and already has accounting entries; left as it is")
			continue
		frappe.db.set_value("Company", company, "default_currency", BASE_CURRENCY, update_modified=False)
		Account = frappe.qb.DocType("Account")
		(
			frappe.qb.update(Account)
			.set(Account.account_currency, BASE_CURRENCY)
			.where((Account.company == company) & (Account.account_currency == currency))
			.run()
		)
		for price_list in frappe.get_all("Price List", filters={"currency": currency}, pluck="name"):
			frappe.db.set_value("Price List", price_list, "currency", BASE_CURRENCY, update_modified=False)
			ItemPrice = frappe.qb.DocType("Item Price")
			(
				frappe.qb.update(ItemPrice)
				.set(ItemPrice.currency, BASE_CURRENCY)
				.where((ItemPrice.price_list == price_list) & (ItemPrice.currency == currency))
				.run()
			)
		changed.append(company)
	if changed:
		frappe.db.set_single_value("Global Defaults", "default_currency", BASE_CURRENCY)
		frappe.db.set_default("currency", BASE_CURRENCY)
		frappe.clear_cache()
	return changed


def setup_currencies():
	for code, symbol in ((BASE_CURRENCY, "د.ع"), (FOREIGN_CURRENCY, "$")):
		if not frappe.db.exists("Currency", code):
			frappe.get_doc({"doctype": "Currency", "currency_name": code, "symbol": symbol}).insert(
				ignore_permissions=True
			)
		currency = frappe.get_doc("Currency", code)
		currency.enabled = 1
		if code == BASE_CURRENCY:
			currency.symbol = symbol
			# fils are no longer in use: amounts show and are spelt out in whole dinars
			currency.fraction = ""
			currency.fraction_units = 1
		currency.save(ignore_permissions=True)


def apply_regional_defaults():
	_set_single_if_field_exists(
		"System Settings",
		# the setup wizard fills its currency from here: without it the field stays empty for Iraq
		{"language": LANGUAGE, "time_zone": TIME_ZONE, "country": COUNTRY, "currency": BASE_CURRENCY},
	)
	_set_single_if_field_exists(
		"Global Defaults",
		{"default_currency": BASE_CURRENCY, "country": COUNTRY},
	)


def create_settings():
	settings = frappe.get_single("Shifa Settings")
	settings.base_currency = settings.base_currency or BASE_CURRENCY
	settings.foreign_currency = settings.foreign_currency or FOREIGN_CURRENCY
	settings.save(ignore_permissions=True)


def _set_single_if_field_exists(doctype, values):
	"""Only touch fields this Frappe version actually has, so upgrades don't break install."""
	meta = frappe.get_meta(doctype)
	for fieldname, value in values.items():
		if meta.has_field(fieldname):
			frappe.db.set_single_value(doctype, fieldname, value)
