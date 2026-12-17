"""Radiology on top of Marley's imaging Observations: a department, common exams and a printout."""

import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

DEPARTMENT = "الأشعة"
PRINT_FORMAT = "Shifa Radiology Report"
ITEM_GROUP = "Services"

# (exam, abbreviation). Prices start at 0: each hospital sets its own on the exam.
EXAMS = [
	("أشعة صدر", "XR-CHEST"),
	("أشعة بطن", "XR-ABD"),
	("أشعة عظام ومفاصل", "XR-BONE"),
	("أشعة عمود فقري", "XR-SPINE"),
	("سونار بطن وحوض", "US-ABD"),
	("سونار حمل", "US-OB"),
	("سونار غدة درقية", "US-THY"),
	("دوبلر أوعية دموية", "US-DOPPLER"),
	("مفراس رأس", "CT-HEAD"),
	("مفراس صدر", "CT-CHEST"),
	("مفراس بطن وحوض", "CT-ABD"),
	("رنين دماغ", "MRI-BRAIN"),
	("رنين عمود فقري", "MRI-SPINE"),
	("ماموغرام", "MAMMO"),
]


def setup_radiology():
	if not frappe.db.exists("Medical Department", DEPARTMENT):
		frappe.get_doc({"doctype": "Medical Department", "department": DEPARTMENT}).insert(ignore_permissions=True)
	_default_print_format()
	if not frappe.db.exists("Item Group", ITEM_GROUP):
		return
	for exam, abbr in EXAMS:
		if not frappe.db.exists("Observation Template", exam):
			make_exam(exam, abbr)


def make_exam(exam, abbr):
	"""A billable imaging exam; its price starts at 0 and the hospital sets its own. Its imaging
	modality (for the PACS worklist) comes from the abbreviation."""
	from shifa.setup.integrations import modality_for_abbr

	modality = modality_for_abbr(abbr) if frappe.get_meta("Observation Template").has_field("shifa_imaging_modality") else None
	return frappe.get_doc(
		{
			"doctype": "Observation Template",
			"observation": exam,
			"observation_category": "Imaging",
			"permitted_data_type": "Text",
			"abbr": abbr,
			"medical_department": DEPARTMENT,
			"is_billable": 1,
			"item_code": exam,
			"item_group": ITEM_GROUP,
			"rate": 0,
			"shifa_imaging_modality": modality,
		}
	).insert(ignore_permissions=True)


def _default_print_format():
	if not frappe.db.exists("Print Format", PRINT_FORMAT) or frappe.get_meta("Observation").default_print_format:
		return
	make_property_setter(
		"Observation", None, "default_print_format", PRINT_FORMAT, "Data", for_doctype=True,
		validate_fields_for_doctype=False,
	)
