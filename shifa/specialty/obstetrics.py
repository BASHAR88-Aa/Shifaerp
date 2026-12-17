"""Obstetrics: the pregnancy file, antenatal visits and their alerts, deliveries and newborns.

Dates follow Naegele's rule (EDD = LMP + 280 days) and the gestational age is counted in completed
weeks and days from the LMP. A visit is flagged for hypertension (140/90 or more), suspected
pre-eclampsia (hypertension with proteinuria from 20 weeks), an abnormal fetal heart rate (outside
110-160), anaemia (Hb under 10) and severe oedema; a pregnancy is high risk with any risk factor,
twins or more, two or more previous caesareans, a mother under 18 or 35 and over, or a visit alert.
A daily job flags pregnancies past 41 weeks."""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, get_datetime, getdate, today

PREGNANCY_DAYS = 280
POST_TERM_DAYS = 287  # 41 weeks
ONGOING = "Ongoing"
CAESAREAN_MODES = ("Elective Caesarean", "Emergency Caesarean")
PROTEINURIA = ("+", "++", "+++")


def gestation(lmp, on_date):
	"""(weeks, days) from the LMP to a date; (0, 0) without both."""
	if not lmp or not on_date:
		return 0, 0
	days = max((getdate(on_date) - getdate(lmp)).days, 0)
	return days // 7, days % 7


def gestational_age(lmp, on_date):
	if not lmp:
		return ""
	weeks, days = gestation(lmp, on_date)
	return f"{weeks}+{days}"


def naegele(lmp):
	return add_days(getdate(lmp), PREGNANCY_DAYS) if lmp else None


def trimester(weeks):
	return "First Trimester" if weeks < 14 else "Second Trimester" if weeks < 28 else "Third Trimester"


def visit_alerts(visit):
	"""The alerts of one antenatal visit, translated, in the order the Odoo suite gives them."""
	alerts = []
	hypertensive = cint(visit.systolic_bp) >= 140 or cint(visit.diastolic_bp) >= 90
	if hypertensive and visit.urine_protein in PROTEINURIA and cint(visit.ga_weeks) >= 20:
		alerts.append(_("Suspected pre-eclampsia"))
	elif hypertensive:
		alerts.append(_("Hypertension"))
	if cint(visit.fetal_heart_rate) and not 110 <= cint(visit.fetal_heart_rate) <= 160:
		alerts.append(_("Abnormal fetal heart rate"))
	if flt(visit.haemoglobin) and flt(visit.haemoglobin) < 10:
		alerts.append(_("Anaemia"))
	if visit.oedema == "Severe":
		alerts.append(_("Severe oedema"))
	return ", ".join(alerts)


def age_in_years(dob, on_date=None):
	if not dob:
		return None
	dob, on_date = getdate(dob), getdate(on_date or today())
	return on_date.year - dob.year - ((on_date.month, on_date.day) < (dob.month, dob.day))


def is_high_risk(pregnancy, dob=None):
	age = age_in_years(dob)
	return bool(
		pregnancy.get("risk_factors")
		or (pregnancy.multiple_pregnancy or "Singleton") != "Singleton"
		or cint(pregnancy.previous_caesareans) >= 2
		or (age is not None and (age < 18 or age >= 35))
		or any(row.alert for row in pregnancy.get("visits") or [])
	)


def is_rh_negative(blood_group):
	return bool(blood_group) and (blood_group.endswith("Negative") or blood_group.endswith("-"))


# --- delivery ------------------------------------------------------------------------------------


def is_pph(mode, blood_loss_ml):
	"""Postpartum haemorrhage: 500 ml after a vaginal birth, 1000 ml after a caesarean."""
	limit = 1000 if mode in CAESAREAN_MODES else 500
	return cint(blood_loss_ml) >= limit


def newborn_flags(baby):
	baby.low_birth_weight = 1 if cint(baby.birth_weight) and cint(baby.birth_weight) < 2500 else 0
	baby.low_apgar = 1 if (cint(baby.apgar_5) or cint(baby.apgar_1)) and cint(baby.apgar_5) < 7 else 0


def register_newborn(delivery, baby):
	"""Open a patient file for a live-born baby: born on the delivery date, the mother as its relation
	and mother's name, and her mobile. Nurses record deliveries without the right to open files, so
	the file is made as the system."""
	if baby.baby_patient or baby.outcome != "Live Birth":
		return baby.baby_patient
	mother = frappe.db.get_value(
		"Patient", delivery.patient, ["patient_name", "first_name", "mobile", "shifa_mother_name"], as_dict=True
	)
	name = (baby.baby_name or "").strip() or _("Baby of {0}").format(mother.patient_name)
	patient = frappe.get_doc(
		{
			"doctype": "Patient",
			"first_name": name,
			"sex": baby.sex,
			"dob": getdate(get_datetime(delivery.delivery_datetime)),
			"mobile": mother.mobile,
			"shifa_mother_name": mother.patient_name,
			"patient_relation": [{"relation": "Mother", "patient": delivery.patient}],
		}
	)
	patient.flags.ignore_permissions = True
	patient.flags.ignore_mandatory = True
	patient.insert()
	baby.baby_patient = patient.name
	if frappe.db.exists("Delivery Newborn", baby.name):
		frappe.db.set_value("Delivery Newborn", baby.name, "baby_patient", patient.name, update_modified=False)
	return patient.name


@frappe.whitelist()
def register_newborns(delivery: str) -> list[str]:
	"""The "Register Newborns" button: a file for each live-born baby of a delivery that has none."""
	doc = frappe.get_doc("Delivery Record", delivery)
	doc.check_permission("write" if doc.docstatus == 0 else "submit")
	if doc.docstatus != 1:
		frappe.throw(_("Submit the delivery first"))
	return [register_newborn(doc, baby) for baby in doc.newborns if baby.outcome == "Live Birth"]


# --- from the encounter --------------------------------------------------------------------------


def ongoing_pregnancy(patient):
	return frappe.db.get_value("Pregnancy", {"patient": patient, "status": ONGOING}, "name")


def encounter_vitals(encounter):
	"""The latest Vital Signs of an encounter, or of the patient on the encounter's day."""
	enc = frappe.db.get_value("Patient Encounter", encounter, ["patient", "encounter_date"], as_dict=True)
	fields = ["name", "weight", "height", "bp_systolic", "bp_diastolic", "signs_date"]
	for filters in (
		{"encounter": encounter, "docstatus": ("!=", 2)},
		{"patient": enc.patient, "signs_date": enc.encounter_date, "docstatus": ("!=", 2)},
	):
		rows = frappe.get_all(
			"Vital Signs", filters=filters, fields=fields, order_by="signs_date desc, signs_time desc, creation desc", limit=1
		)
		if rows:
			return rows[0]
	return None


@frappe.whitelist()
def antenatal_visit(encounter: str) -> dict:
	"""The encounter's "Antenatal Visit" button. Without an ongoing pregnancy the form for a new one
	opens; otherwise the visit is added to it (once per encounter) with the encounter's vital signs."""
	enc = frappe.get_doc("Patient Encounter", encounter)
	enc.check_permission("read")
	pregnancy = ongoing_pregnancy(enc.patient)
	if not pregnancy:
		return {"new": 1, "patient": enc.patient, "practitioner": enc.practitioner}
	doc = frappe.get_doc("Pregnancy", pregnancy)
	doc.check_permission("write")
	if not any(row.encounter == encounter for row in doc.visits):
		vitals = encounter_vitals(encounter) or frappe._dict()
		doc.append(
			"visits",
			{
				"visit_date": enc.encounter_date or today(),
				"encounter": encounter,
				"weight": flt(vitals.weight) or None,
				"systolic_bp": cint(flt(vitals.bp_systolic)) or None,
				"diastolic_bp": cint(flt(vitals.bp_diastolic)) or None,
			},
		)
		doc.save()
	return {"pregnancy": doc.name}


# --- daily job -----------------------------------------------------------------------------------


def post_term_message(pregnancy):
	return _("Post-term pregnancy (41+ weeks): {0}").format(pregnancy.patient_name or pregnancy.patient)


def post_term_alerts():
	"""Daily: a note on each ongoing pregnancy past 41 weeks, and a to-do for its obstetrician, once."""
	limit = add_days(today(), -POST_TERM_DAYS)
	for pregnancy in frappe.get_all(
		"Pregnancy",
		filters={"status": ONGOING, "lmp": ("<=", limit)},
		fields=["name", "patient", "patient_name", "practitioner"],
	):
		message = post_term_message(pregnancy)
		if frappe.db.exists(
			"Comment",
			{"reference_doctype": "Pregnancy", "reference_name": pregnancy.name, "comment_type": "Info", "content": message},
		):
			continue
		frappe.get_doc("Pregnancy", pregnancy.name).add_comment("Info", message)
		user = frappe.db.get_value("Healthcare Practitioner", pregnancy.practitioner, "user_id") if pregnancy.practitioner else None
		if user and frappe.db.get_value("User", user, "enabled"):
			frappe.get_doc(
				{
					"doctype": "ToDo",
					"allocated_to": user,
					"description": message,
					"reference_type": "Pregnancy",
					"reference_name": pregnancy.name,
					"priority": "High",
				}
			).insert(ignore_permissions=True)
