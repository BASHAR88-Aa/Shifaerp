"""The WHO Surgical Safety Checklist on an operation (a Clinical Procedure in an operating room).

Sign In (before anaesthesia) and Time Out (before the incision) must be ticked before the
operation is started, and Sign Out (before the patient leaves the theatre) before it is
completed. The items are those of the hospital's Odoo module. A procedure done outside the
operating rooms (a dressing, an endoscopy in the clinic) is not held by the checklist."""

import frappe
from frappe import _
from frappe.utils import cint

SIGN_IN = "Sign In (before anaesthesia)"
TIME_OUT = "Time Out (before the incision)"
SIGN_OUT = "Sign Out (before leaving the theatre)"

# phase -> [(fieldname, label)]
CHECKLIST = {
	SIGN_IN: [
		("shifa_sign_in_identity", "Patient identity, site and procedure confirmed"),
		("shifa_sign_in_site_marked", "Surgical site marked"),
		("shifa_sign_in_consent", "Consent signed"),
		("shifa_sign_in_anaesthesia_check", "Anaesthesia machine and medication check complete"),
		("shifa_sign_in_allergy", "Known allergies reviewed"),
	],
	TIME_OUT: [
		("shifa_time_out_team", "All team members introduced by name and role"),
		("shifa_time_out_antibiotic", "Antibiotic prophylaxis given within the last 60 minutes"),
		("shifa_time_out_imaging", "Essential imaging displayed"),
	],
	SIGN_OUT: [
		("shifa_sign_out_procedure_recorded", "Name of the procedure recorded"),
		("shifa_sign_out_counts", "Instrument, sponge and needle counts correct"),
		("shifa_sign_out_specimen", "Specimen labelled"),
		("shifa_sign_out_equipment", "Equipment problems addressed"),
	],
}
ALL_ITEMS = [field for items in CHECKLIST.values() for field, _label in items]
PROGRESS_FIELD = "shifa_checklist_progress"


def is_operation(procedure):
	"""An operation is a procedure booked in an operating room."""
	from shifa.surgery.board import theatres

	unit = procedure.get("service_unit")
	return bool(unit) and unit in {t.name for t in theatres()}


def checklist_progress(procedure):
	"""Ticked items as a whole percentage of the twelve, as the Odoo module rounds it."""
	done = sum(1 for field in ALL_ITEMS if cint(procedure.get(field)))
	return round(100 * done / len(ALL_ITEMS))


def missing(procedure, *phases):
	return [
		(phase, label) for phase in phases for field, label in CHECKLIST[phase] if not cint(procedure.get(field))
	]


def require(procedure, *phases):
	"""Refuse with the list of unticked items of these phases."""
	if not is_operation(procedure):
		return
	gaps = missing(procedure, *phases)
	if not gaps:
		return
	stages = ", ".join(_(phase) for phase in phases if any(p == phase for p, _l in gaps))
	items = "<br>".join("• " + _(label) for _phase, label in gaps)
	frappe.throw(
		_("WHO checklist - {0} incomplete:").format(stages) + "<br>" + items,
		title=_("Surgical Safety Checklist"),
	)


def save_ticks(procedure):
	"""The surgeon ticks the items on the open form and presses Start or Complete without updating
	it first: keep what the form sent before checking it."""
	values = {field: cint(procedure.get(field)) for field in ALL_ITEMS}
	values[PROGRESS_FIELD] = checklist_progress(procedure)
	saved = frappe.db.get_value(procedure.doctype, procedure.name, list(values), as_dict=True) or {}
	if any(cint(saved.get(field)) != value for field, value in values.items()):
		procedure.db_set(values)


def set_progress(doc, method=None):
	"""Clinical Procedure validate / before_update_after_submit."""
	if doc.meta.has_field(PROGRESS_FIELD):
		doc.set(PROGRESS_FIELD, checklist_progress(doc))
