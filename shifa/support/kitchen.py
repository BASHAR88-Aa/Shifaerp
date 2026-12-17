"""Kitchen and diet: the doctor's or nurse's diet order on an admission (the current diet and its
history), the day's meal sheets for every admitted patient by ward and bed with their food allergies
and NPO flags, the kitchen's production by diet, delivery to each ward, and the companion meals billed
on the admission.

The rules are the Odoo suite's (hospital_kitchen): a patient without a diet order eats the regular
diet, an NPO patient gets no meal, only food allergies are printed, the sheet follows the patients'
diets until it is prepared, and only delivered companion meals are billed."""

import frappe
from frappe import _
from frappe.utils import cint, today

MEALS = ("Breakfast", "Lunch", "Dinner", "Snack")
DAILY_MEALS = ("Breakfast", "Lunch", "Dinner")
IN_HOSPITAL = ("Admitted", "Discharge Scheduled")


def regular_diet():
	from shifa.setup.support import REGULAR_DIET

	return REGULAR_DIET if frappe.db.exists("Diet Type", REGULAR_DIET) else frappe.db.get_value(
		"Diet Type", {"disabled": 0, "is_npo": 0}, "name", order_by="sequence asc"
	)


def apply_diet_order(order):
	"""Diet Order.after_insert: the admission's current diet, and earlier orders marked replaced."""
	for name in frappe.get_all(
		"Diet Order",
		filters={"inpatient_record": order.inpatient_record, "order_status": "Active", "name": ("!=", order.name)},
		pluck="name",
	):
		frappe.db.set_value("Diet Order", name, "order_status", "Replaced")
	frappe.db.set_value(
		"Inpatient Record",
		order.inpatient_record,
		{
			"shifa_diet_type": order.diet_type,
			"shifa_diet_instructions": order.instructions,
			"shifa_companion_meals": cint(order.companion_meals),
		},
	)


def current_bed(inpatient_record):
	"""(ward, bed) service units the patient is in now."""
	beds = frappe.get_all(
		"Inpatient Occupancy",
		filters={"parent": inpatient_record, "parenttype": "Inpatient Record", "left": 0},
		pluck="service_unit",
		order_by="check_in desc",
		limit=1,
	)
	bed = beds[0] if beds else None
	ward = frappe.db.get_value("Healthcare Service Unit", bed, "parent_healthcare_service_unit") if bed else None
	return ward, bed


def food_allergies(patient):
	allergy = frappe.qb.DocType("Allergy")
	patient_allergy = frappe.qb.DocType("Patient Allergy")
	rows = (
		frappe.qb.from_(patient_allergy)
		.join(allergy)
		.on(patient_allergy.allergy == allergy.name)
		.select(patient_allergy.allergy)
		.where((patient_allergy.patient == patient) & (patient_allergy.status == "Active") & (allergy.category == "Food"))
		.run(pluck=True)
	)
	return ", ".join(dict.fromkeys(rows))


def admitted_patients(company=None):
	filters = {"status": ("in", IN_HOSPITAL)}
	if company:
		filters["company"] = company
	return frappe.get_all(
		"Inpatient Record",
		filters=filters,
		fields=["name", "patient", "patient_name", "shifa_diet_type", "shifa_diet_instructions", "shifa_companion_meals"],
	)


def patient_line(record, default_diet):
	ward, bed = current_bed(record.name)
	diet = record.shifa_diet_type or default_diet
	return {
		"inpatient_record": record.name,
		"patient": record.patient,
		"patient_name": record.patient_name,
		"ward": ward,
		"bed": bed,
		"diet_type": diet,
		"is_npo": cint(frappe.db.get_value("Diet Type", diet, "is_npo")) if diet else 0,
		"instructions": record.shifa_diet_instructions,
		"allergies": food_allergies(record.patient),
		"companion_meals": cint(record.shifa_companion_meals),
	}


def generate_todays_meal_sheets():
	"""Daily: today's breakfast, lunch and dinner sheets for each company, with its admitted patients."""
	created = []
	for company in frappe.get_all("Company", pluck="name"):
		for meal in DAILY_MEALS:
			name = frappe.db.get_value("Meal Sheet", {"meal_date": today(), "meal": meal, "company": company})
			if name:
				sheet = frappe.get_doc("Meal Sheet", name)
			else:
				sheet = frappe.new_doc("Meal Sheet")
				sheet.update({"meal_date": today(), "meal": meal, "company": company})
			if sheet.status == "To Prepare":
				sheet.load_patients()
				sheet.save(ignore_permissions=True)
				created.append(sheet.name)
	return created


def unbilled_companion_meals(patient, company):
	"""Rows for "Get Items From > Healthcare Services": the delivered companion meals of each sheet."""
	item = frappe.db.get_single_value("Shifa Settings", "companion_meal_item")
	if not item:
		return []
	from shifa.surgery.charges import selling_rate

	line = frappe.qb.DocType("Meal Sheet Patient")
	sheet = frappe.qb.DocType("Meal Sheet")
	query = (
		frappe.qb.from_(line)
		.join(sheet)
		.on(line.parent == sheet.name)
		.select(line.name, line.companion_meals)
		.where(
			(line.parenttype == "Meal Sheet")
			& (line.patient == patient)
			& (line.delivered == 1)
			& (line.companion_meals > 0)
			& (line.invoiced == 0)
		)
		.orderby(sheet.meal_date)
	)
	if company:
		query = query.where(sheet.company == company)
	rate = selling_rate(item)
	return [
		{"service": item, "reference_type": "Meal Sheet Patient", "reference_name": row.name, "qty": row.companion_meals, "rate": rate}
		for row in query.run(as_dict=True)
	]


@frappe.whitelist()
def new_diet_order(inpatient_record: str) -> dict:
	"""A new diet order from the admission, starting from its current diet."""
	frappe.has_permission("Diet Order", "create", throw=True)
	record = frappe.db.get_value(
		"Inpatient Record",
		inpatient_record,
		["primary_practitioner", "shifa_diet_type", "shifa_diet_instructions", "shifa_companion_meals"],
		as_dict=True,
	)
	return {
		"inpatient_record": inpatient_record,
		"practitioner": record.primary_practitioner,
		"diet_type": record.shifa_diet_type or regular_diet(),
		"instructions": record.shifa_diet_instructions,
		"companion_meals": record.shifa_companion_meals,
	}


def production(lines):
	"""[(diet, meals)] to cook, NPO patients left out, in the diets' order."""
	counts = {}
	for line in lines:
		if not line.is_npo and line.diet_type:
			counts[line.diet_type] = counts.get(line.diet_type, 0) + 1
	order = {d.name: d.sequence for d in frappe.get_all("Diet Type", fields=["name", "sequence"])}
	return sorted(counts.items(), key=lambda kv: (order.get(kv[0], 99), kv[0]))


def ward_name(ward):
	return (frappe.db.get_value("Healthcare Service Unit", ward, "healthcare_service_unit_name") if ward else None) or _("No Ward")

