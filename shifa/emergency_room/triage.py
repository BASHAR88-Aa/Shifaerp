"""Emergency triage, medico-legal cases and disposition on Marley's Emergency Record.

- The triage nurse records the vital signs and GCS; Shifa suggests an ESI level (1 to 5) from
  them the way the hospital's Odoo module does (simplified ESI decision points A, B and D). Staff
  pick the level they decide, which defaults to the suggestion, and Marley's colour triage
  level follows it.
- A medico-legal case (road accident, assault, burns, poisoning...) keeps the police report
  number, the police station and when the police were told, for the Medico-Legal Register.
- The time the doctor first saw the patient, for the door-to-doctor time.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime

ESI_LEVELS = [
	"1 - Resuscitation",
	"2 - Emergent",
	"3 - Urgent",
	"4 - Less Urgent",
	"5 - Non-Urgent",
]
CASE_TYPES = [
	"Medical",
	"Trauma",
	"Road Traffic Accident",
	"Assault",
	"Fall",
	"Burn",
	"Poisoning",
	"Gunshot / Blast Injury",
	"Obstetric",
	"Pediatric",
	"Psychiatric",
	"Other",
]
# Case types the police must hear about: ticking them marks the visit medico-legal.
MEDICO_LEGAL_CASES = ("Road Traffic Accident", "Assault", "Burn", "Poisoning", "Gunshot / Blast Injury")

# Disposition values Shifa adds to Marley's list.
REFERRED = "Referred to Clinic"
LAMA = "Left Against Medical Advice"
TRANSFERRED = "Transferred"


def suggest_esi_level(sbp=None, pulse=None, rr=None, spo2=None, gcs=None, pain=None, temperature=None):
	"""The ESI level (1-5) suggested by the vital signs, or None without vital signs.

	As the Odoo module computes it: danger-zone vitals give 1 or 2; otherwise a patient with vital
	signs is 3 when tachycardic, tachypnoeic, hypoxic or febrile, else 4. Level 5 is the nurse's
	call (no resources expected), never suggested."""
	sbp, pulse, rr, spo2, gcs = cint(sbp), cint(pulse), cint(rr), cint(spo2), cint(gcs)
	pain, temperature = cint(pain) if pain not in (None, "") else None, flt(temperature)
	if (
		(gcs and gcs <= 8)
		or (spo2 and spo2 < 85)
		or (sbp and sbp < 70)
		or (pulse and (pulse < 40 or pulse > 150))
		or (rr and (rr < 8 or rr > 35))
	):
		return 1
	if (
		(gcs and gcs < 14)
		or (spo2 and spo2 < 92)
		or (sbp and sbp < 90)
		or (pulse and (pulse < 50 or pulse > 120))
		or (rr and rr > 28)
		or (pain is not None and pain >= 8)
		or (temperature and (temperature >= 40 or temperature < 35))
	):
		return 2
	if any((sbp, pulse, rr, spo2)):
		if (pulse and pulse > 100) or (rr and rr > 20) or (spo2 and spo2 < 95) or (temperature and temperature >= 38.5):
			return 3
		return 4
	return None


def esi_label(level):
	return ESI_LEVELS[level - 1] if level else None


def esi_number(label):
	return cint((label or "0").split(" ", 1)[0])


def apply_triage(doc):
	"""Emergency Record before_validate: the suggestion, the decided level and the colour level."""
	level = suggest_esi_level(
		doc.get("shifa_systolic_bp"),
		doc.get("shifa_pulse"),
		doc.get("shifa_respiratory_rate"),
		doc.get("shifa_spo2"),
		doc.get("shifa_gcs"),
		doc.get("shifa_pain_score"),
		doc.get("shifa_temperature"),
	)
	doc.shifa_suggested_esi = esi_label(level)
	if not doc.get("shifa_esi_level") and level:
		doc.shifa_esi_level = doc.shifa_suggested_esi
	decided = esi_number(doc.get("shifa_esi_level"))
	if not decided:
		return
	if doc.has_value_changed("shifa_esi_level") or not doc.get("triage_level"):
		colour = triage_level_for(decided)
		if colour:
			doc.triage_level = colour
	if not doc.get("triage_datetime"):
		doc.triage_datetime = now_datetime()
	if doc.get("status") == "Registered":
		doc.status = "Triaged"
	if decided <= 2 and doc.has_value_changed("shifa_esi_level"):
		doc.flags.shifa_critical_triage = True


def triage_level_for(esi):
	"""Marley's colour levels (red, yellow, green) by their priority: ESI 1-2 the most urgent,
	3 the next, 4-5 the least urgent."""
	levels = frappe.get_all("Triage Level", fields=["name", "priority"], order_by="priority asc")
	if not levels:
		return None
	index = 0 if esi <= 2 else (1 if esi == 3 else 2)
	return levels[min(index, len(levels) - 1)].name


def apply_medico_legal(doc):
	if doc.get("shifa_case_type") in MEDICO_LEGAL_CASES and (doc.is_new() or doc.has_value_changed("shifa_case_type")):
		doc.shifa_medico_legal = 1


def apply_doctor_seen(doc):
	"""The doctor first saw the patient when the attending doctor was named, or treatment began."""
	if doc.get("shifa_doctor_seen_at"):
		return
	if doc.get("attending_practitioner") or doc.get("status") in ("In Treatment", "Awaiting Disposition", "Closed"):
		if doc.get("status") == "Cancelled" or doc.get("disposition") == "Left Without Being Seen":
			return
		doc.shifa_doctor_seen_at = now_datetime()


def check_disposition(doc):
	if doc.get("disposition") == TRANSFERRED and doc.get("status") == "Closed" and not doc.get("shifa_transfer_facility"):
		frappe.throw(_("Please enter the facility the patient is transferred to."))


def before_validate(doc, method=None):
	apply_triage(doc)
	apply_medico_legal(doc)
	apply_doctor_seen(doc)


def validate(doc, method=None):
	check_disposition(doc)


def on_update(doc, method=None):
	"""A level 1 or 2 patient: a comment on the record and a to-do for the attending doctor."""
	if not doc.flags.get("shifa_critical_triage"):
		return
	doc.flags.shifa_critical_triage = False
	message = _("Critical triage level {0}: {1}").format(_(doc.shifa_esi_level), doc.get("chief_complaint") or "")
	doc.add_comment("Comment", message)
	user = (
		frappe.db.get_value("Healthcare Practitioner", doc.attending_practitioner, "user_id")
		if doc.get("attending_practitioner")
		else None
	)
	if user:
		from frappe.desk.form.assign_to import DuplicateToDoError
		from frappe.desk.form.assign_to import add as assign

		try:
			assign(
				{
					"doctype": doc.doctype,
					"name": doc.name,
					"assign_to": [user],
					"description": _("Critical ER patient"),
					"priority": "High",
				},
				ignore_permissions=True,
			)
		except DuplicateToDoError:
			pass


@frappe.whitelist()
def suggest(
	systolic_bp: int | None = None,
	pulse: int | None = None,
	respiratory_rate: int | None = None,
	spo2: int | None = None,
	gcs: int | None = None,
	pain_score: str | None = None,
	temperature: float | None = None,
) -> str | None:
	"""The suggested ESI level while the nurse types the vital signs."""
	return esi_label(suggest_esi_level(systolic_bp, pulse, respiratory_rate, spo2, gcs, pain_score, temperature))


@frappe.whitelist()
def set_disposition(
	emergency_record: str, disposition: str, notes: str | None = None, transfer_facility: str | None = None
) -> None:
	"""Healthcare's Disposition action, with the values Shifa adds and the receiving facility of a
	transfer, which Healthcare's own dialog cannot ask for."""
	doc = frappe.get_doc("Emergency Record", emergency_record)
	doc.check_permission("write")
	options = frappe.get_meta("Emergency Record").get_field("disposition").options.split("\n")
	if disposition not in [o for o in options if o]:
		frappe.throw(_("Unknown disposition {0}").format(disposition))
	if disposition == TRANSFERRED:
		doc.shifa_transfer_facility = transfer_facility
	doc.set_disposition(disposition, notes)
