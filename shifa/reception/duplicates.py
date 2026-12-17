"""Duplicate patient files: Arabic-aware matching when a file is opened, and merging two files.

Names are compared after the spellings that differ between receptionists are made the same (as the
hospital's Odoo module does): hamza forms of alef, taa marbuta and haa, alef maqsura and yaa, the
hamza on waw and yaa, harakat, tatweel and extra spaces. A file is a possible duplicate of another
with the same name and the same mother's name, or the same birth date, or the same mobile and first
name, or the same national ID.

Merging keeps one file: everything recorded on the other (visits, invoices, tests, admissions,
attachments, comments) is moved to it with Frappe's merge rename, the kept file is completed with
what only the other one knew, and the two patients' customer accounts are merged."""

import re

import frappe
from frappe import _
from frappe.model.rename_doc import rename_doc
from frappe.utils import getdate

ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
MERGE_ROLES = ("Healthcare Administrator", "System Manager")
ADMITTED = ("Admission Scheduled", "Admitted", "Discharge Scheduled")
# Filled on the kept file when it has nothing there and the merged one has.
FILL_FIELDS = (
	"shifa_national_id", "shifa_mother_name", "dob", "blood_group", "mobile", "phone", "email",
	"shifa_governorate", "shifa_district", "shifa_payer_contract", "shifa_member_id", "middle_name", "last_name",
)


def normalize_name(value):
	"""A name as compared for duplicates."""
	if not value:
		return None
	value = value.strip().lower()
	value = re.sub("[\u064b-\u0652\u0640]", "", value)  # harakat and tatweel
	value = re.sub("[أإآٱ]", "ا", value)
	value = value.replace("ة", "ه").replace("ى", "ي").replace("ؤ", "و").replace("ئ", "ي")
	value = re.sub(r"\s+", " ", value)
	return value or None


def normalize_digits(value):
	return re.sub(r"\D", "", (value or "").translate(ARABIC_DIGITS))


def phone_key(value):
	digits = normalize_digits(value)
	return digits[-10:] if len(digits) >= 7 else None


def set_match_keys(doc, method=None):
	"""Patient validate: the stored keys the search uses."""
	doc.shifa_name_key = normalize_name(doc.get("patient_name"))
	doc.shifa_mother_key = normalize_name(doc.get("shifa_mother_name"))


def find_duplicates(patient_name, mother_name=None, dob=None, mobile=None, national_id=None, exclude=None):
	"""Names of the files that may be the same person."""
	name_key = normalize_name(patient_name)
	mother_key = normalize_name(mother_name)
	found = set()

	def add(filters):
		filters["name"] = ("!=", exclude or "")
		found.update(frappe.get_all("Patient", filters=filters, pluck="name", limit=20))

	if name_key and mother_key:
		add({"shifa_name_key": name_key, "shifa_mother_key": mother_key})
	if name_key and dob:
		add({"shifa_name_key": name_key, "dob": getdate(dob)})
	key = phone_key(mobile)
	if key and name_key:
		first = name_key.split(" ")[0]
		for name, number in frappe.get_all(
			"Patient",
			filters={"shifa_name_key": ("like", f"{first}%"), "name": ("!=", exclude or ""), "mobile": ("is", "set")},
			fields=["name", "mobile"],
			as_list=True,
			limit=200,
		):
			if phone_key(number) == key:
				found.add(name)
	if national_id:
		add({"shifa_national_id": national_id})
	return sorted(found)


def duplicates_of(doc):
	return find_duplicates(
		doc.get("patient_name"), doc.get("shifa_mother_name"), doc.get("dob"), doc.get("mobile"),
		doc.get("shifa_national_id"), exclude=doc.name if not doc.is_new() else None,
	)


def warn_duplicates(doc, method=None):
	"""Patient validate, on a new file: tell reception about files that may be the same person."""
	if not doc.is_new() or doc.flags.get("ignore_duplicate_warning"):
		return
	names = duplicates_of(doc)
	if not names:
		return
	links = ", ".join(_patient_link(name) for name in names[:5])
	frappe.msgprint(
		_("This patient may already have a file: {0}. Check before using the new file; a Healthcare Administrator can merge the files.").format(links),
		title=_("Possible Duplicate Patient"),
		indicator="orange",
	)


def _patient_link(name):
	label, number = frappe.db.get_value("Patient", name, ["patient_name", "shifa_file_number"]) or (name, None)
	return frappe.utils.get_link_to_form("Patient", name, f"{label} ({number or name})")


@frappe.whitelist()
def get_duplicates(patient: str) -> list[dict]:
	doc = frappe.get_doc("Patient", patient)
	doc.check_permission("read")
	names = duplicates_of(doc)
	return frappe.get_all(
		"Patient",
		filters={"name": ("in", names or [""])},
		fields=["name", "patient_name", "shifa_file_number", "dob", "mobile", "shifa_mother_name", "creation"],
		order_by="creation asc",
	)


@frappe.whitelist(methods=["POST"])
def merge_patients(keep: str, merge: str) -> str:
	"""Move everything of the `merge` file to the `keep` file and delete `merge`."""
	if not set(MERGE_ROLES) & set(frappe.get_roles()):
		frappe.throw(_("Only a Healthcare Administrator can merge patient files"), frappe.PermissionError)
	if keep == merge:
		frappe.throw(_("Select a different patient file to merge"))
	kept = frappe.get_doc("Patient", keep)
	other = frappe.get_doc("Patient", merge)
	if kept.get("inpatient_status") in ADMITTED and other.get("inpatient_status") in ADMITTED:
		frappe.throw(_("Both files have an open admission. Discharge one first."))

	# 1. what only the merged file knows
	fill = {
		field: other.get(field)
		for field in FILL_FIELDS
		if kept.meta.has_field(field) and not kept.get(field) and other.get(field)
	}
	if other.get("inpatient_status") and not kept.get("inpatient_status"):
		fill["inpatient_status"] = other.inpatient_status
		fill["inpatient_record"] = other.get("inpatient_record")
	if fill.get("shifa_national_id"):
		frappe.db.set_value("Patient", merge, "shifa_national_id", None, update_modified=False)
	merged_label = f"{other.patient_name} ({other.get('shifa_file_number') or other.name})"

	# 2. one customer account for the patient
	if other.customer and kept.customer and other.customer != kept.customer:
		rename_doc("Customer", other.customer, kept.customer, merge=True, ignore_permissions=True, rebuild_search=False)
	elif other.customer and not kept.customer:
		fill["customer"] = other.customer

	# 3. every record of the merged file
	rename_doc("Patient", merge, keep, merge=True, ignore_permissions=True, rebuild_search=False)

	if fill:
		frappe.db.set_value("Patient", keep, fill)
	kept = frappe.get_doc("Patient", keep)
	set_match_keys(kept)
	kept.db_set({"shifa_name_key": kept.shifa_name_key, "shifa_mother_key": kept.shifa_mother_key}, update_modified=False)
	kept.add_comment("Edit", _("Merged patient file {0} into this file").format(merged_label))
	return keep


def backfill_match_keys():
	"""Keys for the files saved before duplicate matching (patch)."""
	for name, patient_name, mother in frappe.get_all(
		"Patient", fields=["name", "patient_name", "shifa_mother_name"], as_list=True
	):
		frappe.db.set_value(
			"Patient",
			name,
			{"shifa_name_key": normalize_name(patient_name), "shifa_mother_key": normalize_name(mother)},
			update_modified=False,
		)
