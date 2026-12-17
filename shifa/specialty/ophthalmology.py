"""Ophthalmology: the eye examination of a visit (visual acuity, auto and subjective refraction,
intraocular pressure with the glaucoma alert above 21 mmHg, slit lamp and fundus), the Arabic
glasses prescription, and the patient's previous examinations."""

import frappe
from frappe import _
from frappe.utils import flt

IOP_LIMIT = 21
IOP_MAX = 80


def is_high_iop(iop_od, iop_os):
	return flt(iop_od) > IOP_LIMIT or flt(iop_os) > IOP_LIMIT


def fmt_power(value):
	"""A lens power as written on a prescription: +1.25, -2.00, Plano for zero."""
	value = flt(value, 2)
	if not value:
		return "Plano"
	return f"{value:+.2f}"


def fmt_axis(cyl, axis):
	return f"{int(axis or 0)}°" if flt(cyl) else "-"


@frappe.whitelist()
def open_exam(encounter: str) -> dict:
	"""The eye examination of an encounter, or the values of a new one."""
	frappe.has_permission("Eye Examination", "read", throw=True)
	name = frappe.db.get_value("Eye Examination", {"encounter": encounter}, "name")
	if name:
		return {"name": name}
	enc = frappe.db.get_value(
		"Patient Encounter", encounter, ["patient", "practitioner", "company", "encounter_date"], as_dict=True
	)
	return {
		"new": {
			"patient": enc.patient,
			"encounter": encounter,
			"practitioner": enc.practitioner,
			"company": enc.company,
			"exam_date": enc.encounter_date,
		}
	}


HISTORY_FIELDS = [
	"name", "exam_date", "practitioner_name", "va_best_od", "va_best_os", "sph_od", "cyl_od", "axis_od", "add_od",
	"sph_os", "cyl_os", "axis_os", "add_os", "iop_od", "iop_os", "cup_disc_od", "cup_disc_os", "high_iop", "diagnosis",
]


def history(patient, exclude=None, limit=10):
	"""The patient's previous eye examinations, latest first, with the refraction written out."""
	filters = {"patient": patient}
	if exclude:
		filters["name"] = ("!=", exclude)
	rows = frappe.get_all(
		"Eye Examination", filters=filters, fields=HISTORY_FIELDS, order_by="exam_date desc, creation desc", limit=limit
	)
	for row in rows:
		for eye in ("od", "os"):
			sph, cyl, axis, add = (row.get(f"{k}_{eye}") for k in ("sph", "cyl", "axis", "add"))
			text = fmt_power(sph)
			if flt(cyl):
				text += f" / {fmt_power(cyl)} × {int(axis or 0)}°"
			if flt(add):
				text += f" Add {fmt_power(add)}"
			row[f"rx_{eye}"] = text
	return rows
