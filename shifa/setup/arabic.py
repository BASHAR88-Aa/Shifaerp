"""Lists that Healthcare ships in English, shown in Arabic, and amounts without fils.

Medical departments, prescription durations and dosage forms keep their English record names
(other records link to them) and are shown through their Arabic translation. The triage levels
are renamed: "Emergency" and "Urgent" are also ordinary words elsewhere in the desk, so a
translation for them would change other screens too.
"""

import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

# Code Value holds the statuses of orders ("Active", "Draft"); Price List the default "Standard Selling".
TRANSLATED_LISTS = (
	"Medical Department", "Prescription Duration", "Dosage Form", "Gender", "Code Value", "Price List",
)

TRIAGE_LEVELS = {
	"Emergency": "أحمر - طارئ",
	"Urgent": "أصفر - عاجل",
	"Non-urgent": "أخضر - غير عاجل",
}

# Units a doctor writes a strength in; without "mg" a medication was named "... 500Nos".
STRENGTH_UNITS = ("mg", "g", "mcg", "ml", "IU", "mg/ml", "mg/dL", "mmol/L", "g/dL", "%")

# The dinar has no coins in use: amounts show without three decimal places of fils.
DINAR_NUMBER_FORMAT = "#,###"


def setup_arabic_lists():
	for doctype in TRANSLATED_LISTS:
		if frappe.db.exists("DocType", doctype) and not frappe.get_meta(doctype).translated_doctype:
			make_property_setter(
				doctype, None, "translated_doctype", 1, "Check", for_doctype=True, validate_fields_for_doctype=False
			)
	# practitioners are picked and shown by name, not HLC-PRAC-2026-00001
	if frappe.db.exists("DocType", "Healthcare Practitioner"):
		make_property_setter(
			"Healthcare Practitioner", None, "show_title_field_in_link", 1, "Check", for_doctype=True,
			validate_fields_for_doctype=False,
		)
	rename_triage_levels()
	for uom in STRENGTH_UNITS:
		if not frappe.db.exists("UOM", uom):
			frappe.get_doc({"doctype": "UOM", "uom_name": uom}).insert(ignore_permissions=True)
	if frappe.db.exists("Currency", "IQD"):
		# with one "fraction unit" the desk shows 34,000 instead of 34,000.000
		frappe.db.set_value(
			"Currency", "IQD", {"number_format": DINAR_NUMBER_FORMAT, "fraction": "", "fraction_units": 1}
		)
	frappe.clear_cache()


def rename_triage_levels():
	if not frappe.db.exists("DocType", "Triage Level"):
		return
	for english, arabic in TRIAGE_LEVELS.items():
		if frappe.db.exists("Triage Level", english) and not frappe.db.exists("Triage Level", arabic):
			frappe.rename_doc("Triage Level", english, arabic, force=True)
			frappe.db.set_value("Triage Level", arabic, "triage_level", arabic)
