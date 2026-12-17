"""The day's theatre list: every operation booked in each operating room, in order, with the
patient, the team, the anaesthesia and the WHO checklist. Printed for the theatre door and the
wards that send the patients."""

import frappe
from frappe import _
from frappe.utils import getdate, nowdate

from shifa.surgery.board import get_board

EXTRA_FIELDS = [
	"patient", "patient_age", "patient_sex", "shifa_anaesthesia_type", "shifa_asa_class", "shifa_urgency",
	"shifa_laterality", "shifa_checklist_progress", "inpatient_record",
]


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.date = getdate(filters.get("date") or nowdate())
	return columns(), get_rows(filters)


def columns():
	return [
		{"fieldname": "room", "label": _("Operating Room"), "fieldtype": "Data", "width": 120},
		{"fieldname": "time", "label": _("Time"), "fieldtype": "Data", "width": 65},
		{"fieldname": "patient", "label": _("Patient Name"), "fieldtype": "Data", "width": 160},
		{"fieldname": "file_number", "label": _("File Number"), "fieldtype": "Data", "width": 90},
		{"fieldname": "age_sex", "label": _("Age / Gender"), "fieldtype": "Data", "width": 110},
		{"fieldname": "operation", "label": _("Operation"), "fieldtype": "Data", "width": 170},
		{"fieldname": "laterality", "label": _("Laterality"), "fieldtype": "Data", "width": 80},
		{"fieldname": "urgency", "label": _("Urgency"), "fieldtype": "Data", "width": 80},
		{"fieldname": "surgeon", "label": _("Surgeon"), "fieldtype": "Data", "width": 140},
		{"fieldname": "assistant", "label": _("Assistant Surgeon"), "fieldtype": "Data", "width": 130},
		{"fieldname": "anaesthetist", "label": _("Anaesthetist"), "fieldtype": "Data", "width": 130},
		{"fieldname": "anaesthesia", "label": _("Anaesthesia"), "fieldtype": "Data", "width": 110},
		{"fieldname": "asa_class", "label": _("ASA Class"), "fieldtype": "Data", "width": 70},
		{"fieldname": "ward", "label": _("Admission"), "fieldtype": "Data", "width": 120},
		{"fieldname": "checklist", "label": _("Checklist (%)"), "fieldtype": "Percent", "width": 90},
		{"fieldname": "stage", "label": _("Status"), "fieldtype": "Data", "width": 100},
		{"fieldname": "name", "label": _("Reference"), "fieldtype": "Dynamic Link", "options": "doctype", "width": 140},
		{"fieldname": "doctype", "label": _("Document Type"), "fieldtype": "Data", "hidden": 1},
	]


def get_rows(filters):
	board = get_board(str(filters.date))
	rows = []
	for room in board["rooms"]:
		if filters.get("operating_room") and room["room"] != filters.operating_room:
			continue
		for op in room["operations"]:
			row = frappe._dict(op, room=room["label"], stage=op["stage_label"])
			details = {}
			if op["doctype"] == "Clinical Procedure":
				details = frappe.db.get_value("Clinical Procedure", op["name"], EXTRA_FIELDS, as_dict=True) or {}
			else:
				details = frappe.db.get_value(
					"Patient Appointment", op["name"], ["patient", "patient_age", "patient_sex", "inpatient_record"], as_dict=True
				) or {}
			if details.get("patient"):
				row.file_number = frappe.db.get_value("Patient", details.patient, "shifa_file_number")
			row.age_sex = " / ".join(x for x in (details.get("patient_age"), _(details.patient_sex) if details.get("patient_sex") else None) if x)
			row.anaesthesia = _(details.shifa_anaesthesia_type) if details.get("shifa_anaesthesia_type") else None
			row.asa_class = details.get("shifa_asa_class")
			row.urgency = _(details.shifa_urgency) if details.get("shifa_urgency") else None
			laterality = details.get("shifa_laterality")
			row.laterality = _(laterality) if laterality and laterality != "Not Applicable" else None
			row.checklist = details.get("shifa_checklist_progress")
			row.ward = details.get("inpatient_record")
			rows.append(row)
	return rows
