"""Paediatrics: growth measurements with WHO z-scores and growth charts, and developmental milestones.

Z-scores use the WHO Child Growth Standards' LMS method (shifa.specialty.who_lms), interpolated
between completed months, for children from birth to 60 months; beyond +/-3 SD weight-for-age uses
the WHO restricted computation. Classification: weight-for-age under -3 severely underweight, under
-2 underweight, over +2 possible overweight; length/height-for-age under -3 severely stunted, under -2
stunted; head circumference under -2 microcephaly, over +2 macrocephaly."""

import math

import frappe
from frappe import _
from frappe.utils import cint, escape_html, flt, getdate, today

from shifa.specialty.who_lms import WHO_LMS

DAYS_PER_MONTH = 30.4375
MAX_MONTHS = 60
CHILD_YEARS = 18
# indicator -> Growth Measurement field
INDICATORS = {"wfa": "weight", "lhfa": "height", "hcfa": "head_circumference"}


def lms(indicator, sex, age_months):
	table = WHO_LMS[indicator].get(sex)
	if not table or age_months < 0 or age_months > MAX_MONTHS:
		return None
	low = int(math.floor(age_months))
	high = min(low + 1, MAX_MONTHS)
	frac = age_months - low
	return tuple(a + (b - a) * frac for a, b in zip(table[low], table[high]))


def value_at(l, m, s, z):
	"""The measurement at a z-score."""
	if l == 0:
		return m * math.exp(s * z)
	return m * (1 + l * s * z) ** (1 / l)


def who_zscore(indicator, sex, age_months, value):
	"""WHO LMS z-score, with the WHO restricted computation beyond +/-3 SD for weight-for-age.
	None when there is no value, the sex is not Male/Female or the age is outside 0-60 months."""
	if not value or sex not in ("Male", "Female"):
		return None
	params = lms(indicator, sex, age_months)
	if not params:
		return None
	l, m, s = params
	z = math.log(value / m) / s if l == 0 else ((value / m) ** l - 1) / (l * s)
	if indicator == "wfa" and abs(z) > 3:
		sd3 = value_at(l, m, s, 3 if z > 0 else -3)
		sd2 = value_at(l, m, s, 2 if z > 0 else -2)
		z = (3 + (value - sd3) / (sd3 - sd2)) if z > 0 else (-3 + (value - sd3) / (sd2 - sd3))
	return round(z, 2)


def age_in_months(dob, on_date):
	if not dob or not on_date:
		return 0
	return round((getdate(on_date) - getdate(dob)).days / DAYS_PER_MONTH, 1)


def completed_months(dob, on_date=None):
	if not dob:
		return 0
	dob, on_date = getdate(dob), getdate(on_date or today())
	months = (on_date.year - dob.year) * 12 + on_date.month - dob.month
	return months - (1 if on_date.day < dob.day else 0)


def is_child(dob, on_date=None):
	return bool(dob) and completed_months(dob, on_date) < CHILD_YEARS * 12


def assess(scores):
	"""The growth problems of a set of z-scores (None for a missing one), translated."""
	notes = []
	wfa, lhfa, hcfa = scores.get("wfa"), scores.get("lhfa"), scores.get("hcfa")
	if wfa is not None:
		if wfa < -3:
			notes.append(_("Severely underweight"))
		elif wfa < -2:
			notes.append(_("Underweight"))
		elif wfa > 2:
			notes.append(_("Possible overweight"))
	if lhfa is not None:
		if lhfa < -3:
			notes.append(_("Severely stunted"))
		elif lhfa < -2:
			notes.append(_("Stunted"))
	if hcfa is not None:
		if hcfa < -2:
			notes.append(_("Microcephaly"))
		elif hcfa > 2:
			notes.append(_("Macrocephaly"))
	return notes


def measure(doc):
	"""Fill a Growth Measurement's age, BMI, z-scores and assessment."""
	doc.age_months = age_in_months(doc.dob, doc.measurement_date) if doc.dob else 0
	doc.bmi = flt(doc.weight) / ((flt(doc.height) / 100) ** 2) if flt(doc.weight) and flt(doc.height) else 0
	valid_age = bool(doc.dob) and 0 <= flt(doc.age_months) <= MAX_MONTHS
	scores = {
		indicator: who_zscore(indicator, doc.sex, flt(doc.age_months), flt(doc.get(field))) if valid_age else None
		for indicator, field in INDICATORS.items()
	}
	doc.wfa_z = scores["wfa"] or 0
	doc.lhfa_z = scores["lhfa"] or 0
	doc.hcfa_z = scores["hcfa"] or 0
	doc.has_zscores = 1 if any(v is not None for v in scores.values()) else 0
	notes = assess(scores)
	doc.is_abnormal = 1 if notes else 0
	doc.assessment = ", ".join(notes) if notes else (_("Normal growth") if doc.has_zscores else "")


# --- growth charts -------------------------------------------------------------------------------

CHART_TITLES = {
	"wfa": "Weight-for-age (kg)",
	"lhfa": "Length/height-for-age (cm)",
	"hcfa": "Head circumference-for-age (cm)",
}
CURVE_COLOURS = {-3: "#000000", -2: "#e74c3c", 0: "#27ae60", 2: "#e74c3c", 3: "#000000"}


def growth_svg(indicator, sex, points):
	"""An SVG chart of the WHO -3/-2/0/+2/+3 curves with the child's (age in months, value) points.
	Drawn on the server, so the same chart shows on the form, in a dialog and on paper."""
	title = _(CHART_TITLES[indicator])
	points = sorted((a, v) for a, v in points if v and 0 <= a <= MAX_MONTHS)
	max_age = 24 if not points or max(a for a, _v in points) <= 22 else MAX_MONTHS
	table = WHO_LMS[indicator][sex]
	curves = {z: [(m, value_at(*table[m], z)) for m in range(max_age + 1)] for z in (-3, -2, 0, 2, 3)}
	y_min = min(v for _m, v in curves[-3]) * 0.95
	y_max = max(v for _m, v in curves[3]) * 1.02
	if points:
		y_min = min(y_min, min(v for _a, v in points) * 0.95)
		y_max = max(y_max, max(v for _a, v in points) * 1.05)
	width, height, left, bottom, top, right = 520, 300, 45, 30, 25, 15

	def x(age):
		return left + age / max_age * (width - left - right)

	def y(value):
		return height - bottom - (value - y_min) / (y_max - y_min) * (height - top - bottom)

	background = "#eef6fd" if sex == "Male" else "#fdeef5"
	parts = [
		f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" direction="ltr" '
		f'style="max-width:520px;width:100%;background:{background};border:1px solid #ddd;border-radius:6px">',
		f'<text x="{width - right}" y="16" font-size="13" font-weight="bold" fill="#2c3e50" text-anchor="end">{escape_html(title)}</text>',
	]
	step = 3 if max_age == 24 else 6
	for age in range(0, max_age + 1, step):
		parts.append(
			f'<line x1="{x(age):.1f}" y1="{top}" x2="{x(age):.1f}" y2="{height - bottom}" stroke="#ccc" stroke-width="0.5"/>'
			f'<text x="{x(age):.1f}" y="{height - bottom + 12}" font-size="9" text-anchor="middle" fill="#555">{age}</text>'
		)
	for i in range(7):
		value = y_min + (y_max - y_min) * i / 6
		parts.append(
			f'<line x1="{left}" y1="{y(value):.1f}" x2="{width - right}" y2="{y(value):.1f}" stroke="#ccc" stroke-width="0.5"/>'
			f'<text x="{left - 4}" y="{y(value) + 3:.1f}" font-size="9" text-anchor="end" fill="#555">{value:.1f}</text>'
		)
	parts.append(
		f'<text x="{left}" y="{height - 2}" font-size="9" fill="#555">{escape_html(_("Age (months)"))}</text>'
	)
	for z, curve in curves.items():
		path = " ".join(f"{x(m):.1f},{y(v):.1f}" for m, v in curve)
		parts.append(
			f'<polyline points="{path}" fill="none" stroke="{CURVE_COLOURS[z]}" stroke-width="{2 if z == 0 else 1.2}"/>'
			f'<text x="{width - right - 14:.1f}" y="{y(curve[-1][1]) - 2:.1f}" font-size="9" fill="{CURVE_COLOURS[z]}">{f"{z:+d}" if z else "0"}</text>'
		)
	if len(points) > 1:
		path = " ".join(f"{x(a):.1f},{y(v):.1f}" for a, v in points)
		parts.append(f'<polyline points="{path}" fill="none" stroke="#2c3e50" stroke-width="1.5" stroke-dasharray="3,2"/>')
	for age, value in points:
		parts.append(f'<circle cx="{x(age):.1f}" cy="{y(value):.1f}" r="4" fill="#2980b9" stroke="#fff" stroke-width="1"/>')
	parts.append("</svg>")
	return "".join(parts)


@frappe.whitelist()
def growth_charts(patient: str) -> dict:
	"""The patient's three growth charts and the last assessment, for the "Growth Chart" button."""
	frappe.has_permission("Growth Measurement", "read", throw=True)
	sex, dob = frappe.db.get_value("Patient", patient, ["sex", "dob"])
	if sex not in ("Male", "Female") or not dob:
		frappe.throw(_("The growth chart needs the child's gender and date of birth"))
	rows = frappe.get_all(
		"Growth Measurement",
		filters={"patient": patient},
		fields=["age_months", "weight", "height", "head_circumference", "assessment", "is_abnormal", "measurement_date"],
		order_by="measurement_date asc, creation asc",
	)
	charts = {
		indicator: growth_svg(indicator, sex, [(flt(r.age_months), flt(r.get(field))) for r in rows])
		for indicator, field in INDICATORS.items()
	}
	last = rows[-1] if rows else frappe._dict()
	return {"charts": charts, "assessment": last.assessment or "", "is_abnormal": cint(last.is_abnormal), "count": len(rows)}


# --- from the vital signs ------------------------------------------------------------------------


def height_in_cm(height):
	"""Vital Signs keeps the height in metres; a value over 3 was typed in centimetres."""
	height = flt(height)
	return round(height * 100, 1) if 0 < height <= 3 else height


def growth_from_vital_signs(doc, method=None):
	"""Vital Signs.on_submit: a child's weight and height (and head circumference) become a growth
	measurement, once per vital signs."""
	if not (flt(doc.weight) or flt(doc.height)) or frappe.db.exists("Growth Measurement", {"vital_signs": doc.name}):
		return
	dob = frappe.db.get_value("Patient", doc.patient, "dob")
	if not is_child(dob, doc.signs_date):
		return
	frappe.get_doc(
		{
			"doctype": "Growth Measurement",
			"patient": doc.patient,
			"measurement_date": doc.signs_date or today(),
			"encounter": doc.encounter,
			"vital_signs": doc.name,
			"weight": flt(doc.weight),
			"height": height_in_cm(doc.height),
			"head_circumference": flt(doc.get("shifa_head_circumference")),
		}
	).insert(ignore_permissions=True)


@frappe.whitelist()
def growth_from_encounter(encounter: str) -> dict:
	"""The encounter's "Growth Measurement" button: the measurement made from its vital signs, or the
	values for a new one."""
	from shifa.specialty.obstetrics import encounter_vitals

	enc = frappe.get_doc("Patient Encounter", encounter)
	enc.check_permission("read")
	existing = frappe.db.get_value("Growth Measurement", {"encounter": encounter}, "name")
	if existing:
		return {"name": existing}
	vitals = encounter_vitals(encounter)
	if vitals:
		existing = frappe.db.get_value("Growth Measurement", {"vital_signs": vitals.name}, "name")
		if existing:
			return {"name": existing}
	values = {"patient": enc.patient, "encounter": encounter, "measurement_date": enc.encounter_date or today()}
	if vitals:
		values.update(
			{
				"weight": flt(vitals.weight),
				"height": height_in_cm(vitals.height),
				"head_circumference": flt(frappe.db.get_value("Vital Signs", vitals.name, "shifa_head_circumference"))
				if frappe.get_meta("Vital Signs").has_field("shifa_head_circumference")
				else 0,
			}
		)
	return {"new": values}


# --- milestones ----------------------------------------------------------------------------------


def milestone_status(row, age_months):
	if cint(row.achieved):
		late = cint(row.achieved_age_months) and cint(row.achieved_age_months) > cint(row.alert_month)
		return "Achieved Late" if late else "Achieved"
	if age_months > cint(row.alert_month):
		return "Delayed - Refer"
	if age_months >= cint(row.expected_month):
		return "Due"
	return "Not Yet Due"


def load_milestones(checklist):
	"""Add the active milestones a child's checklist does not have yet."""
	have = {row.milestone for row in checklist.milestones}
	for m in frappe.get_all(
		"Developmental Milestone",
		filters={"disabled": 0},
		fields=["name", "domain", "expected_month", "alert_month"],
		order_by="expected_month asc, sequence asc",
	):
		if m.name not in have:
			checklist.append(
				"milestones",
				{"milestone": m.name, "domain": m.domain, "expected_month": m.expected_month, "alert_month": m.alert_month},
			)


@frappe.whitelist()
def milestone_checklist(patient: str) -> str:
	"""The child's milestone checklist, made with every milestone the first time it is opened."""
	name = frappe.db.get_value("Milestone Checklist", {"patient": patient}, "name")
	if name:
		doc = frappe.get_doc("Milestone Checklist", name)
		doc.check_permission("write")
		before = len(doc.milestones)
		load_milestones(doc)
		if len(doc.milestones) != before:
			doc.save()
		return doc.name
	doc = frappe.get_doc({"doctype": "Milestone Checklist", "patient": patient})
	doc.check_permission("create")
	load_milestones(doc)
	doc.insert()
	return doc.name
