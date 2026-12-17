"""Intensive care: which beds are ICU beds, the hourly flowsheet's derived values and critical
alerts, the SOFA score, and ventilator days (billed once per calendar day on the ventilator).

A bed is an ICU bed when its Healthcare Service Unit Type is ticked "Intensive Care" (the
"عناية مركزة" type is, from setup; a hospital can tick a CCU or NICU type too)."""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

ICU_FIELD = "shifa_intensive_care"
INVASIVE = "Invasive Mechanical Ventilation"
OPEN_ADMISSION = ("Admitted", "Discharge Scheduled")

# (field, low, high): a value below low or above high is critical. GCS 8 or less is too.
CRITICAL_LIMITS = [
	("mean_arterial_pressure", 65, 120),
	("heart_rate", 40, 140),
	("respiratory_rate", 8, 35),
	("spo2", 90, None),
	("temperature", 35, 39.5),
]
CRITICAL_GCS = 8

# Vasopressor support -> cardiovascular SOFA points.
CARDIO_SUPPORT = {
	"No vasopressors": 0,
	"Dopamine ≤ 5 or any Dobutamine": 2,
	"Dopamine > 5 or Adrenaline/Noradrenaline ≤ 0.1": 3,
	"Dopamine > 15 or Adrenaline/Noradrenaline > 0.1": 4,
}


# --- Beds -------------------------------------------------------------------------------------


def current_bed(inpatient_record):
	"""The bed the patient is in now (the last occupancy not yet left)."""
	rows = frappe.get_all(
		"Inpatient Occupancy",
		filters={"parent": inpatient_record, "parenttype": "Inpatient Record", "left": 0},
		fields=["service_unit"],
		order_by="check_in desc, idx desc",
		limit=1,
	)
	return rows[0].service_unit if rows else None


def is_icu_bed(service_unit):
	if not service_unit:
		return False
	unit_type = frappe.db.get_value("Healthcare Service Unit", service_unit, "service_unit_type")
	return bool(unit_type and cint(frappe.db.get_value("Healthcare Service Unit Type", unit_type, ICU_FIELD)))


def icu_unit_types():
	if not frappe.get_meta("Healthcare Service Unit Type").has_field(ICU_FIELD):
		return []
	return frappe.get_all("Healthcare Service Unit Type", filters={ICU_FIELD: 1}, pluck="name")


# --- Flowsheet --------------------------------------------------------------------------------


def mean_arterial_pressure(systolic, diastolic):
	"""(systolic + 2 × diastolic) / 3, rounded; 0 unless both are given."""
	if not systolic or not diastolic:
		return 0
	return round((cint(systolic) + 2 * cint(diastolic)) / 3)


def gcs_total(eye, verbal, motor):
	"""E + V + M, or 0 until all three are scored."""
	parts = (eye, verbal, motor)
	return sum(cint(p) for p in parts) if all(parts) else 0


def critical_reasons(entry):
	"""The values of a flowsheet entry out of the safe range, as "MAP 57 ↓" texts."""
	reasons = []
	meta = frappe.get_meta("ICU Flowsheet")
	for field, low, high in CRITICAL_LIMITS:
		value = flt(entry.get(field))
		if not value:
			continue
		label = _(meta.get_label(field))
		shown = f"{value:g}"
		if low is not None and value < low:
			reasons.append(f"{label} {shown} ↓")
		elif high is not None and value > high:
			reasons.append(f"{label} {shown} ↑")
	total = cint(entry.get("gcs_total"))
	if total and total <= CRITICAL_GCS:
		reasons.append(f"GCS {total}")
	return reasons


def notify_critical(entry):
	"""Tell the admission's doctor: a note on the admission, a bell notification and a to-do."""
	record = frappe.db.get_value(
		"Inpatient Record", entry.inpatient_record, ["patient_name", "primary_practitioner"], as_dict=True
	)
	message = _("ICU critical values for {0}: {1}").format(record.patient_name, entry.critical_reason)
	frappe.get_doc("Inpatient Record", entry.inpatient_record).add_comment("Info", message)
	user = (
		frappe.db.get_value("Healthcare Practitioner", record.primary_practitioner, "user_id")
		if record.primary_practitioner
		else None
	)
	if not user or not frappe.db.get_value("User", user, "enabled"):
		return
	from frappe.desk.doctype.notification_log.notification_log import make_notification_logs

	make_notification_logs(
		frappe._dict(
			subject=message,
			type="Alert",
			document_type="Inpatient Record",
			document_name=entry.inpatient_record,
			from_user=frappe.session.user,
			email_content=message,
		),
		[frappe.db.get_value("User", user, "email") or user],
	)
	frappe.get_doc(
		{
			"doctype": "ToDo",
			"allocated_to": user,
			"description": message,
			"reference_type": "Inpatient Record",
			"reference_name": entry.inpatient_record,
			"priority": "High",
			"assigned_by": frappe.session.user,
		}
	).insert(ignore_permissions=True)


# --- SOFA -------------------------------------------------------------------------------------


def threshold_score(value, bounds):
	"""bounds: ascending lower bounds for scores 1..4 (value >= bound -> that score)."""
	score = 0
	for index, bound in enumerate(bounds, start=1):
		if value >= bound:
			score = index
	return score


def sofa_scores(values):
	"""The six organ scores, the PaO2/FiO2 ratio and the total, from a SOFA Score's inputs."""
	v = frappe._dict(values)
	pao2, fio2 = flt(v.pao2), cint(v.fio2)
	pf = pao2 / (fio2 / 100.0) if pao2 and fio2 else 0.0
	ventilated = cint(v.respiratory_support)

	respiration = 0
	if pf:
		if pf < 100 and ventilated:
			respiration = 4
		elif pf < 200 and ventilated:
			respiration = 3
		elif pf < 300:
			respiration = 2
		elif pf < 400:
			respiration = 1

	platelets = flt(v.platelets)
	if not platelets or platelets >= 150:
		coagulation = 0
	elif platelets >= 100:
		coagulation = 1
	elif platelets >= 50:
		coagulation = 2
	elif platelets >= 20:
		coagulation = 3
	else:
		coagulation = 4

	liver = threshold_score(flt(v.bilirubin), [1.2, 2.0, 6.0, 12.0]) if flt(v.bilirubin) else 0

	cardiovascular = CARDIO_SUPPORT.get(v.cardio_support or "No vasopressors", 0)
	if not cardiovascular and cint(v.mean_arterial_pressure) and cint(v.mean_arterial_pressure) < 70:
		cardiovascular = 1

	gcs = cint(v.gcs) or 15
	cns = 0 if gcs >= 15 else 1 if gcs >= 13 else 2 if gcs >= 10 else 3 if gcs >= 6 else 4

	renal = threshold_score(flt(v.creatinine), [1.2, 2.0, 3.5, 5.0]) if flt(v.creatinine) else 0
	urine = cint(v.urine_output_24h)
	if urine:
		if urine < 200:
			renal = 4
		elif urine < 500:
			renal = max(renal, 3)

	return frappe._dict(
		pf_ratio=pf,
		score_respiration=respiration,
		score_coagulation=coagulation,
		score_liver=liver,
		score_cardiovascular=cardiovascular,
		score_cns=cns,
		score_renal=renal,
		total_score=respiration + coagulation + liver + cardiovascular + cns + renal,
	)


@frappe.whitelist()
def sofa_defaults(inpatient_record):
	"""What the last flowsheet readings say, to start a SOFA score: MAP, GCS, FiO2, ventilation and
	the urine of the last 24 hours."""
	frappe.has_permission("ICU Flowsheet", "read", throw=True)
	last = frappe.get_all(
		"ICU Flowsheet",
		filters={"inpatient_record": inpatient_record},
		fields=["mean_arterial_pressure", "gcs_total", "fio2", "ventilation", "reading_time"],
		order_by="reading_time desc",
		limit=1,
	)
	if not last:
		return {}
	last = last[0]
	since = frappe.utils.add_to_date(last.reading_time, hours=-24)
	urine = frappe.get_all(
		"ICU Flowsheet",
		filters={"inpatient_record": inpatient_record, "reading_time": (">", since)},
		pluck="urine_output_ml",
	)
	return {
		"mean_arterial_pressure": last.mean_arterial_pressure or None,
		"gcs": last.gcs_total or None,
		"fio2": last.fio2 or None,
		"respiratory_support": 1 if last.ventilation == INVASIVE else 0,
		"urine_output_24h": sum(cint(u) for u in urine) or None,
	}


# --- Ventilator days --------------------------------------------------------------------------


def sync_ventilator_days(inpatient_record):
	"""One ICU Ventilator Day per calendar day with a flowsheet reading on invasive ventilation.
	A day no longer backed by a reading is removed unless it was already invoiced."""
	if not inpatient_record:
		return
	dates = {
		getdate(t)
		for t in frappe.get_all(
			"ICU Flowsheet",
			filters={"inpatient_record": inpatient_record, "ventilation": INVASIVE},
			pluck="reading_time",
		)
	}
	existing = frappe.get_all(
		"ICU Ventilator Day",
		filters={"inpatient_record": inpatient_record},
		fields=["name", "ventilation_date", "invoiced"],
	)
	have = {getdate(row.ventilation_date) for row in existing}
	for row in existing:
		if getdate(row.ventilation_date) not in dates and not row.invoiced:
			frappe.delete_doc("ICU Ventilator Day", row.name, ignore_permissions=True, force=True)
	for day in sorted(dates - have):
		frappe.get_doc(
			{"doctype": "ICU Ventilator Day", "inpatient_record": inpatient_record, "ventilation_date": day}
		).insert(ignore_permissions=True)


def ventilator_days(inpatient_record):
	return frappe.db.count("ICU Ventilator Day", {"inpatient_record": inpatient_record})


def ventilator_item():
	return frappe.db.get_single_value("Shifa Settings", "ventilator_item")


def unbilled_ventilator_days(patient, company):
	"""Rows for "Get Items From > Healthcare Services": one line per ventilator day not invoiced."""
	item = ventilator_item()
	if not item:
		return []
	from shifa.surgery.charges import selling_rate

	rate = selling_rate(item)
	days = frappe.get_all(
		"ICU Ventilator Day",
		filters={"patient": patient, "company": company, "invoiced": 0},
		fields=["name", "ventilation_date"],
		order_by="ventilation_date asc",
	)
	return [
		{
			"service": item,
			"reference_type": "ICU Ventilator Day",
			"reference_name": day.name,
			"qty": 1,
			"rate": rate,
		}
		for day in days
	]


def unbilled_ventilator_days_of_admission(inpatient_record):
	if not ventilator_item():
		return []
	return frappe.get_all(
		"ICU Ventilator Day",
		filters={"inpatient_record": inpatient_record, "invoiced": 0},
		pluck="ventilation_date",
		order_by="ventilation_date asc",
	)
