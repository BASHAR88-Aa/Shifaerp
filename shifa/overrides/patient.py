import re

import frappe
from frappe import _
from frappe.model.naming import getseries

NATIONAL_ID_LENGTH = 12
FILE_NUMBER_SERIES = "SHIFA-FILE-"
FILE_NUMBER_DIGITS = 6


def next_file_number():
	"""The next patient file number, digits only so any barcode scanner and keyboard read it."""
	return getseries(FILE_NUMBER_SERIES, FILE_NUMBER_DIGITS)


def set_file_number(doc):
	if doc.meta.has_field("shifa_file_number") and not doc.get("shifa_file_number"):
		doc.shifa_file_number = next_file_number()


def validate(doc, method=None):
	set_file_number(doc)
	national_id = (doc.get("shifa_national_id") or "").strip()
	# Accept Arabic-Indic digits typed on Arabic keyboards.
	national_id = national_id.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")).replace(" ", "")
	doc.shifa_national_id = national_id or None
	if not national_id:
		return

	if not re.fullmatch(rf"\d{{{NATIONAL_ID_LENGTH}}}", national_id):
		frappe.throw(
			_("National ID Number must be exactly {0} digits").format(NATIONAL_ID_LENGTH),
			title=_("Invalid National ID"),
		)

	duplicate = frappe.db.get_value(
		"Patient",
		{"shifa_national_id": national_id, "name": ("!=", doc.name or "")},
		["name", "patient_name"],
		as_dict=True,
	)
	if duplicate:
		frappe.throw(
			_("This National ID Number is already registered for patient {0} ({1})").format(
				frappe.bold(duplicate.patient_name), duplicate.name
			),
			title=_("Duplicate Patient"),
		)
