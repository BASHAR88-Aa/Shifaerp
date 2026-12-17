"""The hospital's monthly statistics for the Ministry of Health, as the Odoo module prints them:
outpatient visits by department (new and follow-up), emergency visits, admissions, discharges,
deaths, operations by category, deliveries and births, beds, occupied bed-days, bed occupancy and
average length of stay. Each count is split by gender and the Ministry's age groups."""

from datetime import datetime, timedelta

import frappe
from frappe import _
from frappe.utils import add_days, add_months, date_diff, flt, get_datetime, get_first_day, get_last_day, getdate, nowdate

from shifa.management import ward_bed_conditions

AGE_GROUPS = [("age_0", 0, 1), ("age_1", 1, 5), ("age_5", 5, 15), ("age_15", 15, 45), ("age_45", 45, 65), ("age_65", 65, 200)]
ATTENDED = ("Checked In", "Closed")
DEATH = "Death Notification"
BIRTH = "Birth Notification"


def execute(filters=None):
	filters = frappe._dict(filters or {})
	last_month = add_months(getdate(nowdate()), -1)
	filters.from_date = getdate(filters.get("from_date") or get_first_day(last_month))
	filters.to_date = getdate(filters.get("to_date") or get_last_day(last_month))
	return columns(), get_rows(filters)


def columns():
	cols = [
		{"fieldname": "section", "label": _("Section"), "fieldtype": "Data", "width": 150},
		{"fieldname": "indicator", "label": _("Indicator"), "fieldtype": "Data", "width": 220},
		{"fieldname": "total", "label": _("Total"), "fieldtype": "Float", "width": 90},
		{"fieldname": "male", "label": _("Male"), "fieldtype": "Int", "width": 70},
		{"fieldname": "female", "label": _("Female"), "fieldtype": "Int", "width": 70},
		{"fieldname": "new", "label": _("New"), "fieldtype": "Int", "width": 70},
		{"fieldname": "follow_up", "label": _("Follow-up"), "fieldtype": "Int", "width": 80},
	]
	labels = {"age_0": _("Under 1"), "age_1": "1-4", "age_5": "5-14", "age_15": "15-44", "age_45": "45-64", "age_65": "65+"}
	cols += [{"fieldname": key, "label": labels[key], "fieldtype": "Int", "width": 65} for key, _lo, _hi in AGE_GROUPS]
	return cols


# ---------- counting ----------


class Patients:
	"""Sex and birth date of the patients counted, read once."""

	def __init__(self):
		self.cache = {}

	def load(self, names):
		missing = [n for n in set(names) if n and n not in self.cache]
		for row in frappe.get_all("Patient", filters={"name": ("in", missing or [""])}, fields=["name", "sex", "dob"]):
			self.cache[row.name] = row

	def get(self, name):
		return self.cache.get(name) or frappe._dict()


def age_on(dob, day):
	if not dob:
		return None
	dob, day = getdate(dob), getdate(day)
	return day.year - dob.year - ((day.month, day.day) < (dob.month, dob.day))


def tally(section, indicator, people, patients):
	"""A row counting [(patient, date, extra)], split by gender and age group."""
	row = frappe._dict(section=section, indicator=indicator, total=0, male=0, female=0)
	for key, _lo, _hi in AGE_GROUPS:
		row[key] = 0
	for patient, day, *_rest in people:
		info = patients.get(patient)
		row.total += 1
		if info.sex == "Male":
			row.male += 1
		elif info.sex == "Female":
			row.female += 1
		age = age_on(info.dob, day)
		if age is not None:
			for key, low, high in AGE_GROUPS:
				if low <= age < high:
					row[key] += 1
					break
	return row


def number_row(section, indicator, value):
	"""A figure that is not split by gender or age (beds, rates)."""
	return frappe._dict(section=section, indicator=indicator, total=value)


# ---------- the statistics ----------


def get_rows(filters):
	start = datetime.combine(filters.from_date, datetime.min.time())
	stop = datetime.combine(add_days(filters.to_date, 1), datetime.min.time())
	company = filters.get("company")
	patients = Patients()
	rows = []
	rows += outpatients(filters, company, patients)
	rows += emergency(start, stop, company, patients)
	rows += inpatients(filters, start, stop, company, patients)
	rows += operations(filters, company, patients)
	rows += births(filters, company, patients)
	return rows


def with_company(conditions, company):
	if company:
		conditions["company"] = company
	return conditions


def outpatients(filters, company, patients):
	section = _("Outpatient Visits")
	visits = frappe.get_all(
		"Patient Appointment",
		filters=with_company(
			{
				"status": ("in", ATTENDED),
				"appointment_date": ("between", (filters.from_date, filters.to_date)),
				"procedure_template": ("is", "not set"),
			},
			company,
		),
		fields=["name", "patient", "appointment_date", "department"],
		order_by="appointment_date asc, appointment_time asc",
	)
	patients.load(v.patient for v in visits)
	# a visit is new when the patient had no attended visit before it
	earlier = {
		row.patient
		for row in frappe.get_all(
			"Patient Appointment",
			filters={
				"status": ("in", ATTENDED),
				"appointment_date": ("<", filters.from_date),
				"patient": ("in", list({v.patient for v in visits}) or [""]),
			},
			fields=["patient"],
			distinct=True,
		)
	}
	seen = set(earlier)
	by_department = {}
	for visit in visits:
		visit.is_new = visit.patient not in seen
		seen.add(visit.patient)
		by_department.setdefault(visit.department or _("Not Set"), []).append(visit)

	def visit_row(indicator, group):
		row = tally(section, indicator, [(v.patient, v.appointment_date) for v in group], patients)
		row.new = len([v for v in group if v.is_new])
		row.follow_up = len(group) - row.new
		return row

	rows = [visit_row(department, group) for department, group in sorted(by_department.items())]
	total = visit_row(_("Total Outpatient Visits"), visits)
	total.bold = 1
	return [*rows, total]


def emergency(start, stop, company, patients):
	records = frappe.get_all(
		"Emergency Record",
		filters=with_company({"arrival_datetime": ("between", (start, stop - timedelta(seconds=1))), "status": ("!=", "Cancelled")}, company),
		fields=["patient", "arrival_datetime", "disposition", "shifa_medico_legal"],
	)
	patients.load(r.patient for r in records)
	section = _("Emergency")
	people = [(r.patient, r.arrival_datetime) for r in records]
	return [
		tally(section, _("Emergency Visits"), people, patients),
		tally(section, _("Admitted from Emergency"), [(r.patient, r.arrival_datetime) for r in records if r.disposition == "Admitted"], patients),
		tally(section, _("Medico-Legal Cases"), [(r.patient, r.arrival_datetime) for r in records if r.shifa_medico_legal], patients),
	]


def inpatients(filters, start, stop, company, patients):
	section = _("Inpatients")
	admissions = frappe.get_all(
		"Inpatient Record",
		filters=with_company({"admitted_datetime": ("between", (start, stop - timedelta(seconds=1))), "status": ("!=", "Cancelled")}, company),
		fields=["patient", "admitted_datetime", "medical_department"],
	)
	discharges = frappe.get_all(
		"Inpatient Record",
		filters=with_company({"discharge_datetime": ("between", (start, stop - timedelta(seconds=1))), "status": "Discharged"}, company),
		fields=["patient", "admitted_datetime", "discharge_datetime"],
	)
	deaths = death_records(filters, start, stop, company)
	patients.load([a.patient for a in admissions] + [d.patient for d in discharges] + [d[0] for d in deaths])

	rows = [tally(section, _("Admissions"), [(a.patient, a.admitted_datetime) for a in admissions], patients)]
	by_department = {}
	for admission in admissions:
		by_department.setdefault(admission.medical_department or _("Not Set"), []).append(admission)
	for department, group in sorted(by_department.items()):
		row = tally(section, "    " + department, [(a.patient, a.admitted_datetime) for a in group], patients)
		rows.append(row)
	rows.append(tally(section, _("Discharges"), [(d.patient, d.discharge_datetime) for d in discharges], patients))
	rows.append(tally(section, _("Deaths"), deaths, patients))

	days = date_diff(filters.to_date, filters.from_date) + 1
	beds = frappe.db.count("Healthcare Service Unit", ward_bed_conditions(company))
	bed_days = occupied_bed_days(start, stop, company)
	stays = [
		(get_datetime(d.discharge_datetime) - get_datetime(d.admitted_datetime)).total_seconds() / 86400
		for d in discharges
		if d.admitted_datetime and d.discharge_datetime
	]
	rows += [
		number_row(section, _("Beds"), beds),
		number_row(section, _("Occupied Bed-Days"), flt(bed_days, 1)),
		number_row(section, _("Bed Occupancy Rate (%)"), flt(100 * bed_days / (beds * days), 1) if beds and days else 0),
		number_row(section, _("Average Length of Stay (Days)"), flt(sum(stays) / len(stays), 1) if stays else 0),
	]
	return rows


def death_records(filters, start, stop, company):
	"""[(patient, date)]: death notifications, and emergency deaths without one."""
	certificates = frappe.get_all(
		"Medical Certificate",
		filters=with_company({"certificate_type": DEATH, "docstatus": 1, "issue_date": ("between", (filters.from_date, filters.to_date))}, company),
		fields=["patient", "issue_date", "death_datetime"],
	)
	certified = {c.patient for c in certificates}
	deaths = [(c.patient, c.death_datetime or c.issue_date) for c in certificates]
	for record in frappe.get_all(
		"Emergency Record",
		filters=with_company({"disposition": "Deceased", "disposition_datetime": ("between", (start, stop - timedelta(seconds=1)))}, company),
		fields=["patient", "disposition_datetime"],
	):
		if record.patient not in certified:
			deaths.append((record.patient, record.disposition_datetime))
	return deaths


def occupied_bed_days(start, stop, company):
	"""Hours each ward bed was occupied inside the period, as days."""
	beds = frappe.get_all("Healthcare Service Unit", filters=ward_bed_conditions(company), pluck="name")
	if not beds:
		return 0
	now = datetime.now()
	seconds = 0
	for stay in frappe.get_all(
		"Inpatient Occupancy",
		filters={"service_unit": ("in", beds), "check_in": ("<", stop), "parenttype": "Inpatient Record"},
		fields=["check_in", "check_out", "left"],
	):
		check_out = get_datetime(stay.check_out) if stay.left and stay.check_out else min(now, stop)
		begin, end = max(get_datetime(stay.check_in), start), min(check_out, stop)
		if end > begin:
			seconds += (end - begin).total_seconds()
	return seconds / 86400


def operations(filters, company, patients):
	from shifa.surgery.board import theatres

	section = _("Operations")
	procedures = frappe.get_all(
		"Clinical Procedure",
		filters=with_company(
			{
				"status": "Completed",
				"start_date": ("between", (filters.from_date, filters.to_date)),
				"service_unit": ("in", [t.name for t in theatres()] or [""]),
			},
			company,
		),
		fields=["patient", "start_date", "procedure_template"],
	)
	patients.load(p.patient for p in procedures)
	categories = dict(
		frappe.get_all(
			"Clinical Procedure Template",
			filters={"name": ("in", list({p.procedure_template for p in procedures}) or [""])},
			fields=["name", "shifa_operation_category"],
			as_list=True,
		)
	)
	by_category = {}
	for procedure in procedures:
		by_category.setdefault(categories.get(procedure.procedure_template) or "", []).append(procedure)
	rows = [tally(section, _("Operations Performed"), [(p.patient, p.start_date) for p in procedures], patients)]
	for category in ("Minor Operation", "Intermediate Operation", "Major Operation", "Super Major Operation", ""):
		group = by_category.get(category)
		if group:
			label = _(category) if category else _("Category Not Set")
			rows.append(tally(section, "    " + label, [(p.patient, p.start_date) for p in group], patients))
	return rows


def births(filters, company, patients):
	"""Deliveries and births from the birth notifications (one per baby)."""
	notices = frappe.get_all(
		"Medical Certificate",
		filters=with_company({"certificate_type": BIRTH, "docstatus": 1, "issue_date": ("between", (filters.from_date, filters.to_date))}, company),
		fields=["mother", "patient", "issue_date", "birth_datetime", "delivery_type", "birth_outcome"],
	)
	if not notices:
		return []
	section = _("Deliveries")
	mothers = [(n.mother or n.patient, n.birth_datetime or n.issue_date) for n in notices]
	deliveries = {(m, getdate(d)) for m, d in mothers}
	patients.load(m for m, _d in mothers)
	return [
		number_row(section, _("Deliveries"), len(deliveries)),
		number_row(section, _("Caesarean Sections"), len({(n.mother or n.patient, getdate(n.birth_datetime or n.issue_date)) for n in notices if n.delivery_type == "Caesarean"})),
		number_row(section, _("Live Births"), len([n for n in notices if n.birth_outcome == "Live Birth"])),
		number_row(section, _("Stillbirths"), len([n for n in notices if n.birth_outcome == "Stillbirth"])),
	]
