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


EMERGENCY_SERIES = "ER-.YYYY.-"


def before_insert(doc, method=None):
	"""An unidentified emergency patient is filed as "مجهول 00007" instead of under the whole
	description ("man ~40, road accident"), which stays on the Emergency Record. The ED's
	"Identify Patient" later merges the file into the real one."""
	if doc.get("naming_series") == EMERGENCY_SERIES and (doc.name or "").startswith("ER-"):
		doc.first_name = _("Unidentified")
		doc.middle_name = None
		doc.last_name = doc.name.rsplit("-", 1)[-1]


def validate(doc, method=None):
	set_file_number(doc)
	normalise_mobile(doc)
	if doc.is_new():
		refuse_same_name_and_mobile(doc)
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


def normalise_mobile(doc):
	"""Iraqi mobiles: 07XXXXXXXXX. Arabic digits, spaces and the +964 / 00964 prefix are accepted
	and stored in that one form, so searching and the duplicate check find the patient."""
	mobile = (doc.get("mobile") or "").translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
	mobile = re.sub(r"[\s\-()]", "", mobile)
	if not mobile:
		doc.mobile = None
		return
	mobile = re.sub(r"^(\+|00)964", "0", mobile)
	if re.fullmatch(r"7\d{9}", mobile):
		mobile = "0" + mobile
	if not re.fullmatch(r"07\d{9}", mobile):
		if not doc.is_new() and not doc.has_value_changed("mobile"):
			return  # an old file saved before this check: do not block other edits
		frappe.throw(
			_("Mobile number must be 11 digits starting with 07, for example 07701234567"),
			title=_("Invalid Mobile Number"),
		)
	doc.mobile = mobile


def refuse_same_name_and_mobile(doc):
	"""Most visitors bring no national ID, so the same full name with the same mobile is the
	only sign that reception is registering someone who already has a file."""
	mobile = (doc.get("mobile") or "").strip()
	name = " ".join((doc.get("patient_name") or "").split())
	if not mobile or not name:
		return
	for existing in frappe.get_all(
		"Patient", filters={"mobile": mobile}, fields=["name", "patient_name", "shifa_file_number"]
	):
		if " ".join((existing.patient_name or "").split()) == name:
			frappe.throw(
				_("{0} with mobile {1} already has a file: {2}. Open that file instead of making a new one.").format(
					frappe.bold(name),
					mobile,
					frappe.utils.get_link_to_form("Patient", existing.name, existing.shifa_file_number or existing.name),
				),
				title=_("Duplicate Patient"),
			)
