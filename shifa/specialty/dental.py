"""Dental clinic: the patient's FDI dental chart (permanent 11-48, primary 51-85) with a condition
per tooth and surface, treatment plans with a price estimate per tooth and procedure, recording
the procedures done on a visit (the chart follows), and billing them through "Get Items From >
Healthcare Services" on the invoice."""

import frappe
from frappe import _
from frappe.utils import flt, getdate, today

# FDI numbering, as the chart draws them: the patient's right on the viewer's left.
UPPER = [18, 17, 16, 15, 14, 13, 12, 11, 21, 22, 23, 24, 25, 26, 27, 28]
LOWER = [48, 47, 46, 45, 44, 43, 42, 41, 31, 32, 33, 34, 35, 36, 37, 38]
UPPER_PRIMARY = [55, 54, 53, 52, 51, 61, 62, 63, 64, 65]
LOWER_PRIMARY = [85, 84, 83, 82, 81, 71, 72, 73, 74, 75]
PERMANENT_TEETH = [f"{q}{n}" for q in (1, 2, 3, 4) for n in range(1, 9)]
PRIMARY_TEETH = [f"{q}{n}" for q in (5, 6, 7, 8) for n in range(1, 6)]
TEETH = PERMANENT_TEETH + PRIMARY_TEETH

SURFACE_LETTERS = set("MODBLI")
CONDITION_COLORS = {
	"Sound": "#ffffff",
	"Caries": "#e74c3c",
	"Filling": "#3498db",
	"Crown": "#f1c40f",
	"Root Canal Treated": "#9b59b6",
	"Missing": "#7f8c8d",
	"Implant": "#1abc9c",
	"Bridge": "#e67e22",
	"Fractured": "#c0392b",
	"Mobile Tooth": "#f39c12",
	"Impacted": "#34495e",
}
DARK_CONDITIONS = ("Missing", "Impacted", "Root Canal Treated", "Caries", "Fractured")
QUADRANTS = {
	"1": "Upper Right", "2": "Upper Left", "3": "Lower Left", "4": "Lower Right",
	"5": "Upper Right", "6": "Upper Left", "7": "Lower Left", "8": "Lower Right",
}
PERMANENT_TYPES = {
	"1": "Central Incisor", "2": "Lateral Incisor", "3": "Canine", "4": "First Premolar",
	"5": "Second Premolar", "6": "First Molar", "7": "Second Molar", "8": "Third Molar (Wisdom)",
}
PRIMARY_TYPES = {"1": "Central Incisor", "2": "Lateral Incisor", "3": "Canine", "4": "First Molar", "5": "Second Molar"}
OPEN_PLAN = ("Proposed", "Accepted", "In Progress")


def is_primary(code):
	return str(code)[:1] in "5678"


def tooth_name(code):
	code = str(code)
	if code not in TEETH:
		return code
	types = PRIMARY_TYPES if is_primary(code) else PERMANENT_TYPES
	name = f"{_(types[code[1]])} - {_(QUADRANTS[code[0]])}"
	return f"{name} ({_('primary')})" if is_primary(code) else name


def clean_surfaces(surfaces):
	"""Upper case, each letter once, in the usual M O D B L order; only M, O, D, B, L and I."""
	surfaces = (surfaces or "").replace(" ", "").replace(",", "").upper()
	if set(surfaces) - SURFACE_LETTERS:
		frappe.throw(_("Use only the letters M, O, D, B, L (I for incisal) for the surfaces."))
	return "".join(letter for letter in "MODBLI" if letter in surfaces)


def default_dentition(dob):
	if not dob:
		return "Permanent Teeth"
	years = (getdate(today()) - getdate(dob)).days / 365.25
	return "Primary Teeth" if years < 6 else ("Mixed Dentition" if years < 13 else "Permanent Teeth")


def chart_state(chart):
	"""The latest condition of each tooth on a Dental Chart: {tooth: row}. The latest by date, then by
	order in the table."""
	state = {}
	for row in sorted(chart.conditions, key=lambda r: (getdate(r.date or today()), r.idx)):
		state[row.tooth] = row
	return state


def planned_teeth(patient):
	"""Teeth with a procedure still planned on an open treatment plan."""
	plan = frappe.qb.DocType("Dental Treatment Plan")
	item = frappe.qb.DocType("Dental Treatment Plan Item")
	rows = (
		frappe.qb.from_(item)
		.join(plan)
		.on(item.parent == plan.name)
		.select(item.tooth)
		.distinct()
		.where(
			(plan.patient == patient)
			& plan.status.isin(OPEN_PLAN)
			& (item.parenttype == "Dental Treatment Plan")
			& (item.status == "Planned")
			& item.tooth.isnotnull()
			& (item.tooth != "")
		)
		.run(pluck=True)
	)
	return sorted(rows)


def chart_meta(patient):
	"""What the chart on the form needs besides its rows: colours, tooth names, planned teeth."""
	return {
		"colors": CONDITION_COLORS,
		"dark": DARK_CONDITIONS,
		"names": {code: tooth_name(code) for code in TEETH},
		"planned": planned_teeth(patient) if patient else [],
		"rows": {"upper": UPPER, "lower": LOWER, "upper_primary": UPPER_PRIMARY, "lower_primary": LOWER_PRIMARY},
	}


def get_or_create_chart(patient, practitioner=None):
	if frappe.db.exists("Dental Chart", patient):
		return frappe.get_doc("Dental Chart", patient)
	chart = frappe.get_doc({"doctype": "Dental Chart", "patient": patient, "practitioner": practitioner})
	chart.insert()
	return chart


@frappe.whitelist()
def open_chart(patient: str, encounter: str | None = None) -> str:
	"""The patient's dental chart, opened the first time it is asked for."""
	frappe.has_permission("Dental Chart", "read", throw=True)
	practitioner = frappe.db.get_value("Patient Encounter", encounter, "practitioner") if encounter else None
	if not frappe.db.exists("Dental Chart", patient):
		frappe.has_permission("Dental Chart", "create", throw=True)
	return get_or_create_chart(patient, practitioner).name


@frappe.whitelist()
def open_plan(patient: str, encounter: str | None = None) -> dict:
	"""The patient's open treatment plan, or the values of a new one."""
	frappe.has_permission("Dental Treatment Plan", "read", throw=True)
	name = frappe.db.get_value(
		"Dental Treatment Plan", {"patient": patient, "status": ("in", OPEN_PLAN)}, "name", order_by="plan_date desc, creation desc"
	)
	if name:
		return {"name": name}
	values = {"patient": patient}
	if encounter:
		values.update(
			frappe.db.get_value("Patient Encounter", encounter, ["practitioner", "company"], as_dict=True) or {}
		)
		values["encounter"] = encounter
	return {"new": values}


def record_condition(patient, tooth, condition, surfaces=None, encounter=None, note=None, date=None):
	chart = get_or_create_chart(patient)
	chart.append(
		"conditions",
		{
			"tooth": str(tooth),
			"condition": condition,
			"surfaces": surfaces,
			"encounter": encounter,
			"note": note,
			"date": date or today(),
		},
	)
	chart.save()
	return chart


@frappe.whitelist()
def add_to_plan(patient: str, procedure: str, tooth: str | None = None, surfaces: str | None = None,
		encounter: str | None = None) -> str:
	"""Plan a procedure on a tooth from the chart: on the patient's open plan, or a new one."""
	frappe.has_permission("Dental Treatment Plan", "write", throw=True)
	found = open_plan(patient, encounter)
	plan = frappe.get_doc("Dental Treatment Plan", found["name"]) if found.get("name") else frappe.get_doc(
		dict(found["new"], doctype="Dental Treatment Plan")
	)
	plan.append("items", {"procedure": procedure, "tooth": tooth, "surfaces": surfaces})
	plan.save()
	return plan.name


def unbilled_dental_procedures(patient, company):
	"""Rows for "Get Items From > Healthcare Services": each procedure done and not invoiced yet, at
	its net price after the plan's discount. Healthcare marks the plan line invoiced when the invoice
	is submitted (and clears it on cancel)."""
	plan = frappe.qb.DocType("Dental Treatment Plan")
	item = frappe.qb.DocType("Dental Treatment Plan Item")
	rows = (
		frappe.qb.from_(item)
		.join(plan)
		.on(item.parent == plan.name)
		.select(item.name, item.item, item.amount, item.tooth, item.surfaces)
		.where(
			(plan.patient == patient)
			& (item.parenttype == "Dental Treatment Plan")
			& (item.status == "Done")
			& (item.invoiced == 0)
			& item.item.isnotnull()
			& (item.item != "")
			& ((plan.company == company) | plan.company.isnull() | (plan.company == ""))
		)
		.orderby(item.done_date)
		.run(as_dict=True)
	)
	return [
		{
			"service": row.item,
			"reference_type": "Dental Treatment Plan Item",
			"reference_name": row.name,
			"qty": 1,
			"rate": flt(row.amount),
			"description": _("Tooth {0}").format(f"{row.tooth} {row.surfaces or ''}".strip()) if row.tooth else None,
		}
		for row in rows
	]


def net_amount(rate, discount):
	return flt(flt(rate) * (1 - flt(discount) / 100.0), 2)


def to_list(rows):
	if isinstance(rows, str):
		rows = frappe.parse_json(rows)
	return [str(r) for r in (rows or [])]


@frappe.whitelist()
def procedure_price(item: str) -> float:
	from shifa.surgery.charges import selling_rate

	return selling_rate(item)
