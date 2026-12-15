"""Numbers the hospital's management looks at: revenue by service line and the day's activity."""

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

# Service lines, in display order.
CONSULTATIONS = "Consultations"
LABORATORY = "Laboratory"
RADIOLOGY = "Radiology"
BEDS = "Rooms and Beds"
OPERATIONS = "Operations"
PHARMACY = "Pharmacy and Supplies"
OTHER = "Other Services"
SERVICE_LINES = [CONSULTATIONS, LABORATORY, RADIOLOGY, BEDS, OPERATIONS, PHARMACY, OTHER]

BED_REFERENCES = ("Inpatient Occupancy", "Emergency Occupancy")
CONSULTATION_REFERENCES = ("Patient Appointment", "Emergency Record", "Patient Encounter")


def item_service_lines():
	"""Item code -> service line, from the masters that create billing items."""
	lines = {}

	def mark(items, line):
		for item in items:
			if item:
				lines.setdefault(item, line)

	mark(
		frappe.get_all("Observation Template", filters={"observation_category": "Imaging"}, pluck="item"),
		RADIOLOGY,
	)
	mark(frappe.get_all("Lab Test Template", pluck="item"), LABORATORY)
	mark(
		frappe.get_all("Observation Template", filters={"observation_category": "Laboratory"}, pluck="item"),
		LABORATORY,
	)
	unit_types = frappe.get_all("Healthcare Service Unit Type", fields=["item", "inpatient_occupancy", "is_ot"])
	mark([u.item for u in unit_types if u.is_ot], OPERATIONS)
	mark([u.item for u in unit_types if u.inpatient_occupancy], BEDS)
	mark(frappe.get_all("Clinical Procedure Template", pluck="item"), OPERATIONS)
	mark(frappe.get_all("Surgery Package", pluck="item"), OPERATIONS)
	from shifa.setup.surgery import ANAESTHESIA_ITEM

	mark([ANAESTHESIA_ITEM], OPERATIONS)

	consultation_items = [
		frappe.db.get_single_value("Healthcare Settings", "op_consulting_charge_item"),
		frappe.db.get_single_value("Healthcare Settings", "inpatient_visit_charge_item"),
		frappe.db.get_single_value("Healthcare Settings", "registration_item"),
		frappe.db.get_single_value("Shifa Settings", "emergency_item"),
	]
	consultation_items += frappe.get_all("Healthcare Practitioner", pluck="op_consulting_charge_item")
	consultation_items += frappe.get_all("Healthcare Practitioner", pluck="inpatient_visit_charge_item")
	mark(consultation_items, CONSULTATIONS)
	return lines


def service_line(row, lines):
	if row.reference_dt in BED_REFERENCES:
		return BEDS
	if row.item_code in lines:
		return lines[row.item_code]
	if row.reference_dt in CONSULTATION_REFERENCES:
		return CONSULTATIONS
	if row.reference_dt == "Lab Test":
		return LABORATORY
	if row.is_stock_item or row.item_group == "Drug":
		return PHARMACY
	return OTHER


def revenue_by_service_line(company, from_date, to_date):
	si = frappe.qb.DocType("Sales Invoice")
	sii = frappe.qb.DocType("Sales Invoice Item")
	item = frappe.qb.DocType("Item")
	rows = (
		frappe.qb.from_(sii)
		.join(si)
		.on(sii.parent == si.name)
		.left_join(item)
		.on(item.name == sii.item_code)
		.select(
			si.name.as_("invoice"), sii.item_code, sii.item_group, sii.reference_dt,
			sii.base_net_amount, item.is_stock_item,
		)
		.where(
			(si.docstatus == 1)
			& (si.company == company)
			& (si.posting_date >= from_date)
			& (si.posting_date <= to_date)
		)
		.run(as_dict=True)
	)
	lines = item_service_lines()
	totals = {line: frappe._dict(line=line, amount=0.0, invoices=set()) for line in SERVICE_LINES}
	for row in rows:
		total = totals[service_line(row, lines)]
		total.amount += flt(row.base_net_amount)
		total.invoices.add(row.invoice)
	return [totals[line] for line in SERVICE_LINES]


def cash_received(company, from_date, to_date):
	rows = frappe.get_all(
		"Payment Entry",
		filters={
			"company": company,
			"docstatus": 1,
			"payment_type": "Receive",
			"party_type": "Customer",
			"posting_date": ("between", (from_date, to_date)),
		},
		fields=[{"SUM": "base_received_amount", "as": "total"}],
	)
	return flt(rows[0].total) if rows else 0.0


def ward_bed_conditions(company=None):
	"""Inpatient beds in the wards. Emergency beds hold patients for hours, not admissions, so
	they are left out of occupancy."""
	from shifa.setup.emergency import ED_BED_TYPE

	conditions = {"inpatient_occupancy": 1, "is_group": 0, "service_unit_type": ("!=", ED_BED_TYPE)}
	if company:
		conditions["company"] = company
	return conditions


def bed_occupancy(company=None):
	"""Occupied and total ward beds right now."""
	conditions = ward_bed_conditions(company)
	total = frappe.db.count("Healthcare Service Unit", conditions)
	occupied = frappe.db.count("Healthcare Service Unit", {**conditions, "occupancy_status": "Occupied"})
	return occupied, total


@frappe.whitelist()
def bed_occupancy_card(filters=None):
	"""Number Card: percentage of beds in use now."""
	frappe.has_permission("Healthcare Service Unit", "read", throw=True)
	filters = frappe.parse_json(filters) or {}
	occupied, total = bed_occupancy(filters.get("company"))
	return {"value": flt(occupied * 100 / total, 1) if total else 0, "fieldtype": "Percent"}


def activity(company, from_date, to_date):
	"""Patient counts for the period."""
	span = ("between", (from_date, to_date))
	timespan = ("between", (f"{from_date} 00:00:00", f"{to_date} 23:59:59"))
	return frappe._dict(
		# A still-unidentified emergency patient is not counted: once identified the file is merged
		# into the patient's real one, which may already exist.
		new_patients=frappe.db.count(
			"Patient", {"creation": timespan, "name": ("not like", "ER-%"), "status": ("!=", "Disabled")}
		),
		outpatient_visits=frappe.db.count(
			"Patient Appointment",
			{"company": company, "appointment_date": span, "status": ("not in", ("Cancelled", "No Show"))},
		),
		emergency_visits=frappe.db.count(
			"Emergency Record", {"company": company, "arrival_datetime": timespan, "status": ("!=", "Cancelled")}
		),
		admissions=frappe.db.count("Inpatient Record", {"company": company, "admitted_datetime": timespan}),
		discharges=frappe.db.count("Inpatient Record", {"company": company, "discharge_datetime": timespan}),
	)


def outstanding(company):
	"""What patients and contracts still owe, from submitted invoices."""
	rows = frappe.get_all(
		"Sales Invoice",
		filters={"company": company, "docstatus": 1, "outstanding_amount": (">", 0)},
		fields=["outstanding_amount", "shifa_contract_role", "conversion_rate"],
	)
	contracts = sum(flt(r.outstanding_amount) * flt(r.conversion_rate or 1) for r in rows if r.shifa_contract_role == "Contract Share")
	patients = sum(flt(r.outstanding_amount) * flt(r.conversion_rate or 1) for r in rows if r.shifa_contract_role != "Contract Share")
	return patients, contracts
