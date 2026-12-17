"""Every patient in an intensive care bed now: the bed, the last flowsheet reading (vital signs,
GCS, oxygen or ventilator), days on the ventilator, the last SOFA score and any critical values."""

import frappe
from frappe import _
from frappe.utils import cint, flt

from shifa.inpatient.icu import INVASIVE, OPEN_ADMISSION, icu_unit_types


def execute(filters=None):
	filters = frappe._dict(filters or {})
	rows = get_rows(filters)
	return get_columns(), rows, None, None, get_summary(rows)


def get_columns():
	return [
		{"fieldname": "bed", "label": _("Bed"), "fieldtype": "Link", "options": "Healthcare Service Unit", "width": 150},
		{"fieldname": "patient_name", "label": _("Patient"), "fieldtype": "Data", "width": 170},
		{"fieldname": "inpatient_record", "label": _("Inpatient Record"), "fieldtype": "Link", "options": "Inpatient Record", "width": 130},
		{"fieldname": "doctor", "label": _("Doctor"), "fieldtype": "Data", "width": 130},
		{"fieldname": "reading_time", "label": _("Last Reading"), "fieldtype": "Datetime", "width": 140},
		{"fieldname": "heart_rate", "label": _("HR"), "fieldtype": "Int", "width": 60},
		{"fieldname": "blood_pressure", "label": _("BP"), "fieldtype": "Data", "width": 80},
		{"fieldname": "mean_arterial_pressure", "label": _("MAP"), "fieldtype": "Int", "width": 60},
		{"fieldname": "spo2", "label": _("SpO2 (%)"), "fieldtype": "Int", "width": 70},
		{"fieldname": "respiratory_rate", "label": _("RR"), "fieldtype": "Int", "width": 60},
		{"fieldname": "temperature", "label": _("Temp (°C)"), "fieldtype": "Float", "precision": 1, "width": 70},
		{"fieldname": "gcs_total", "label": _("GCS"), "fieldtype": "Int", "width": 60},
		{"fieldname": "ventilation", "label": _("Oxygen / Ventilation"), "fieldtype": "Data", "width": 170},
		{"fieldname": "fio2", "label": _("FiO2 (%)"), "fieldtype": "Int", "width": 70},
		{"fieldname": "peep", "label": _("PEEP"), "fieldtype": "Float", "precision": 0, "width": 60},
		{"fieldname": "ventilator_days", "label": _("Ventilator Days"), "fieldtype": "Int", "width": 90},
		{"fieldname": "sofa", "label": _("Last SOFA"), "fieldtype": "Int", "width": 80},
		{"fieldname": "critical_reason", "label": _("Critical Values"), "fieldtype": "Data", "width": 220},
		{"fieldname": "is_critical", "label": _("Critical"), "fieldtype": "Check", "hidden": 1},
		{"fieldname": "on_ventilator", "label": _("On Ventilator"), "fieldtype": "Check", "hidden": 1},
	]


def icu_beds(filters):
	types = icu_unit_types()
	if not types:
		return []
	unit_filters = {"service_unit_type": ("in", types), "is_group": 0}
	if filters.get("company"):
		unit_filters["company"] = filters.company
	if filters.get("ward"):
		lft, rgt = frappe.db.get_value("Healthcare Service Unit", filters.ward, ["lft", "rgt"])
		unit_filters["lft"] = (">", lft)
		unit_filters["rgt"] = ("<", rgt)
	return frappe.get_all("Healthcare Service Unit", filters=unit_filters, pluck="name")


def get_rows(filters):
	beds = icu_beds(filters)
	if not beds:
		return []
	occupancies = frappe.get_all(
		"Inpatient Occupancy",
		filters={"parenttype": "Inpatient Record", "service_unit": ("in", beds), "left": 0},
		fields=["parent", "service_unit"],
		order_by="service_unit asc",
	)
	rows = []
	for occ in occupancies:
		record = frappe.db.get_value(
			"Inpatient Record",
			occ.parent,
			["name", "patient_name", "status", "primary_practitioner"],
			as_dict=True,
		)
		if not record or record.status not in OPEN_ADMISSION:
			continue
		row = frappe._dict(
			bed=occ.service_unit,
			patient_name=record.patient_name,
			inpatient_record=record.name,
			doctor=frappe.db.get_value("Healthcare Practitioner", record.primary_practitioner, "practitioner_name")
			if record.primary_practitioner
			else "",
			ventilator_days=frappe.db.count("ICU Ventilator Day", {"inpatient_record": record.name}),
		)
		last = frappe.get_all(
			"ICU Flowsheet",
			filters={"inpatient_record": record.name},
			fields=[
				"reading_time",
				"heart_rate",
				"systolic_bp",
				"diastolic_bp",
				"mean_arterial_pressure",
				"spo2",
				"respiratory_rate",
				"temperature",
				"gcs_total",
				"ventilation",
				"fio2",
				"peep",
				"is_critical",
				"critical_reason",
			],
			order_by="reading_time desc",
			limit=1,
		)
		if last:
			last = last[0]
			row.update(last)
			row.blood_pressure = f"{last.systolic_bp}/{last.diastolic_bp}" if last.systolic_bp and last.diastolic_bp else ""
			row.on_ventilator = 1 if last.ventilation == INVASIVE else 0
			row.ventilation = _(last.ventilation) if last.ventilation else ""
			for field in ("heart_rate", "mean_arterial_pressure", "spo2", "respiratory_rate", "gcs_total", "fio2"):
				row[field] = cint(row[field]) or None
			row.temperature = flt(row.temperature) or None
			row.peep = flt(row.peep) or None
		sofa = frappe.get_all(
			"SOFA Score",
			filters={"inpatient_record": record.name},
			fields=["total_score"],
			order_by="assessment_date desc, creation desc",
			limit=1,
		)
		row.sofa = sofa[0].total_score if sofa else None
		rows.append(row)
	return rows


def get_summary(rows):
	return [
		{"label": _("ICU Patients"), "value": len(rows), "datatype": "Int"},
		{"label": _("On Ventilator"), "value": sum(1 for r in rows if r.get("on_ventilator")), "datatype": "Int", "indicator": "Orange"},
		{"label": _("Critical Values"), "value": sum(1 for r in rows if r.get("is_critical")), "datatype": "Int", "indicator": "Red"},
	]
