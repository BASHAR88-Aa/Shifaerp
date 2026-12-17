"""Vaccinations: a child's plan from an immunization schedule and the date of birth, giving a dose
(batch, expiry, site, who gave it), adverse events, the daily overdue check, and billing the doses
given through "Get Items From > Healthcare Services" on the invoice."""

import frappe
from dateutil.relativedelta import relativedelta
from frappe import _
from frappe.utils import getdate, today

UNIT_DAYS = {"Day": 1, "Week": 7, "Month": 30, "Year": 365}
UNIT_DELTA = {"Day": "days", "Week": "weeks", "Month": "months", "Year": "years"}
UNIT_LABELS = {"Day": "Days", "Week": "Weeks", "Month": "Months", "Year": "Years"}
OPEN = ("Scheduled", "Overdue")


def age_days(age_value, age_unit):
	return int(age_value or 0) * UNIT_DAYS[age_unit or "Month"]


def due_date(dob, age_value, age_unit):
	return getdate(dob) + relativedelta(**{UNIT_DELTA[age_unit or "Month"]: int(age_value or 0)})


def age_label(age_value, age_unit):
	if not age_value:
		return _("At birth")
	return f"{age_value} {_(UNIT_LABELS[age_unit or 'Month'])}"


def default_schedule():
	return frappe.db.get_value("Immunization Schedule", {"is_default": 1, "disabled": 0}, "name")


@frappe.whitelist()
def generate_plan(patient: str, schedule: str | None = None) -> list[str]:
	"""Plan every dose of the schedule the child does not have yet, due by the date of birth.
	A dose already due is planned as overdue. Running it again adds nothing."""
	frappe.has_permission("Vaccination", "create", throw=True)
	schedule = schedule or default_schedule()
	if not schedule:
		frappe.throw(_("Please define a default immunization schedule."))
	patient_name, dob = frappe.db.get_value("Patient", patient, ["patient_name", "dob"])
	if not dob:
		frappe.throw(_("Please set the date of birth of {0}.").format(patient_name))
	planned = set(frappe.get_all("Vaccination", filters={"patient": patient, "schedule": schedule}, pluck="schedule_dose"))
	company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value("Global Defaults", "default_company")
	created = []
	for dose in frappe.get_doc("Immunization Schedule", schedule).doses:
		if dose.name in planned:
			continue
		due = due_date(dob, dose.age_value, dose.age_unit)
		route, site = frappe.db.get_value("Vaccine", dose.vaccine, ["route", "default_site"])
		doc = frappe.get_doc(
			{
				"doctype": "Vaccination",
				"patient": patient,
				"vaccine": dose.vaccine,
				"schedule": schedule,
				"schedule_dose": dose.name,
				"dose_label": dose.dose_label,
				"age_label": age_label(dose.age_value, dose.age_unit),
				"due_date": due,
				"route": route,
				"site": site,
				"company": company,
				"status": "Overdue" if due < getdate(today()) else "Scheduled",
			}
		)
		doc.insert()
		created.append(doc.name)
	return created


@frappe.whitelist()
def mark_past_doses_given(patient: str, before: str | None = None) -> int:
	"""Doses the child already had elsewhere (e.g. a primary health care centre): every open dose due
	before a date (today by default) is recorded as given there on its due date."""
	frappe.has_permission("Vaccination", "write", throw=True)
	before = getdate(before or today())
	doses = frappe.get_all(
		"Vaccination",
		filters={"patient": patient, "status": ("in", OPEN), "due_date": ("<", before)},
		pluck="name",
	)
	for name in doses:
		doc = frappe.get_doc("Vaccination", name)
		doc.update({"status": "Given", "given_elsewhere": 1, "given_date": doc.due_date})
		doc.save()
	if doses:
		frappe.get_doc("Patient", patient).add_comment(
			"Info", _("{0} past doses recorded as given elsewhere.").format(len(doses))
		)
	return len(doses)


def mark_overdue():
	"""Daily: a scheduled dose whose due date has passed becomes overdue."""
	frappe.db.set_value(
		"Vaccination",
		{"status": "Scheduled", "due_date": ("<", today())},
		"status",
		"Overdue",
		update_modified=False,
	)


def unbilled_vaccinations(patient, company):
	"""Rows for "Get Items From > Healthcare Services": each dose given here, whose vaccine has a
	billing item, not invoiced yet. Healthcare marks the Vaccination invoiced when the invoice is
	submitted (and clears it on cancel)."""
	from shifa.surgery.charges import selling_rate

	vaccination = frappe.qb.DocType("Vaccination")
	vaccine = frappe.qb.DocType("Vaccine")
	rows = (
		frappe.qb.from_(vaccination)
		.join(vaccine)
		.on(vaccination.vaccine == vaccine.name)
		.select(vaccination.name, vaccine.item)
		.where(
			(vaccination.patient == patient)
			& (vaccination.status == "Given")
			& (vaccination.given_elsewhere == 0)
			& (vaccination.invoiced == 0)
			& (vaccine.item.isnotnull())
			& (vaccine.item != "")
			& ((vaccination.company == company) | vaccination.company.isnull() | (vaccination.company == ""))
		)
		.orderby(vaccination.given_date)
		.run(as_dict=True)
	)
	return [
		{"service": row.item, "reference_type": "Vaccination", "reference_name": row.name, "qty": 1, "rate": selling_rate(row.item)}
		for row in rows
	]
