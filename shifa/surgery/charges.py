"""What an operation costs beyond the operation itself, added to it when it is completed:
the operating room, the anaesthetist, and the consumables used.

The operation's own fee is billed from the doctor's order. These lines were never billed: the
operating room had a price but nothing put it on the bill, there was no anaesthetist, and the
consumables left the store without reaching the patient's account (Healthcare bills them only for
procedures made without an order)."""

import frappe
from frappe import _
from frappe.utils import flt

from shifa.setup.surgery import ANAESTHESIA_ITEM

OPERATING_ROOM = "Operating Room"
ANAESTHESIA = "Anaesthesia"
CONSUMABLE = "Consumable"


def selling_rate(item_code, price_list=None):
	price_list = price_list or frappe.db.get_single_value("Selling Settings", "selling_price_list") or "Standard Selling"
	return flt(
		frappe.db.get_value("Item Price", {"item_code": item_code, "price_list": price_list, "selling": 1}, "price_list_rate")
	)


def operation_charges(procedure):
	"""The lines to add for a completed procedure, as dicts for its Surgery Charge table."""
	charges = []

	if procedure.service_unit:
		unit_type = frappe.db.get_value("Healthcare Service Unit", procedure.service_unit, "service_unit_type")
		item, is_billable, rate, occupancy = (
			frappe.db.get_value(
				"Healthcare Service Unit Type", unit_type, ["item", "is_billable", "rate", "inpatient_occupancy"]
			)
			if unit_type
			else (None, 0, 0, 0)
		)
		# a ward bed is billed by the stay; an operating room (no occupancy) per operation
		if item and is_billable and not occupancy:
			charges.append(
				{"charge_type": OPERATING_ROOM, "item_code": item, "qty": 1, "rate": selling_rate(item, procedure.price_list) or flt(rate)}
			)

	anaesthetist = procedure.get("shifa_anaesthetist")
	if anaesthetist and frappe.db.exists("Item", ANAESTHESIA_ITEM):
		fee = flt(frappe.db.get_value("Clinical Procedure Template", procedure.procedure_template, "shifa_anaesthesia_fee"))
		charges.append(
			{
				"charge_type": ANAESTHESIA,
				"item_code": ANAESTHESIA_ITEM,
				"practitioner": anaesthetist,
				"qty": 1,
				"rate": fee or selling_rate(ANAESTHESIA_ITEM, procedure.price_list),
			}
		)

	# Healthcare bills the consumables itself only for a procedure made without an order or a booking
	healthcare_bills_them = (
		procedure.get("invoice_separately_as_consumables") and not procedure.service_request and not procedure.appointment
	)
	if procedure.consume_stock and not healthcare_bills_them:
		for row in procedure.items:
			if flt(row.qty) > 0:
				charges.append(
					{
						"charge_type": CONSUMABLE,
						"item_code": row.item_code,
						"qty": flt(row.qty),
						"rate": selling_rate(row.item_code, procedure.price_list),
					}
				)

	for charge in charges:
		charge["amount"] = flt(charge["qty"]) * flt(charge["rate"])
	return charges


def add_operation_charges(procedure):
	"""Once per procedure, after it is completed."""
	if procedure.get("shifa_surgery_charges"):
		return
	for charge in operation_charges(procedure):
		row = procedure.append("shifa_surgery_charges", charge)
		row.db_insert()


def unbilled_charges(patient, company):
	"""Rows for Sales Invoice.set_healthcare_services, like Healthcare's own unbilled services."""
	charge = frappe.qb.DocType("Surgery Charge")
	procedure = frappe.qb.DocType("Clinical Procedure")
	rows = (
		frappe.qb.from_(charge)
		.join(procedure)
		.on(charge.parent == procedure.name)
		.select(charge.name, charge.item_code, charge.qty, charge.rate, charge.charge_type, procedure.name.as_("procedure"))
		.where(
			(charge.parenttype == "Clinical Procedure")
			& (procedure.patient == patient)
			& (procedure.company == company)
			& (procedure.docstatus == 1)
			& (charge.invoiced == 0)
		)
		.run(as_dict=True)
	)
	return [
		{
			"service": row.item_code,
			"reference_type": "Surgery Charge",
			"reference_name": row.name,
			"qty": row.qty,
			"rate": row.rate,
		}
		for row in rows
	]


def unbilled_charges_of_admission(inpatient_record):
	return frappe.get_all(
		"Surgery Charge",
		filters={
			"parenttype": "Clinical Procedure",
			"invoiced": 0,
			"parent": ("in", frappe.get_all("Clinical Procedure", {"inpatient_record": inpatient_record, "docstatus": 1}, pluck="name") or [""]),
		},
		fields=["item_code", "amount"],
	)


@frappe.whitelist()
def get_healthcare_services_to_invoice(
	patient: str, customer: str, company: str, link_customer: bool | int | float | str = False
) -> list[dict]:
	"""Healthcare's "Get Items From > Healthcare Services", with the operation charges, the ICU
	ventilator days, the vaccines given, the dental procedures done, the dialysis sessions, the
	physiotherapy packages, the blood units issued and their crossmatches, the companion meals, the
	ambulance trips and the patient's surgery packages."""
	from healthcare.healthcare.utils import get_healthcare_services_to_invoice as healthcare_services

	from shifa.inpatient.icu import unbilled_ventilator_days
	from shifa.specialty.dental import unbilled_dental_procedures
	from shifa.specialty.dialysis import unbilled_dialysis_sessions
	from shifa.specialty.physiotherapy import unbilled_therapy_packages
	from shifa.specialty.vaccination import unbilled_vaccinations
	from shifa.support.ambulance import unbilled_ambulance_trips
	from shifa.support.blood_bank import unbilled_blood
	from shifa.support.kitchen import unbilled_companion_meals
	from shifa.surgery.packages import apply_packages

	return apply_packages(
		patient,
		healthcare_services(patient, customer, company, link_customer)
		+ unbilled_charges(patient, company)
		+ unbilled_ventilator_days(patient, company)
		+ unbilled_vaccinations(patient, company)
		+ unbilled_dental_procedures(patient, company)
		+ unbilled_dialysis_sessions(patient, company)
		+ unbilled_therapy_packages(patient, company)
		+ unbilled_blood(patient, company)
		+ unbilled_companion_meals(patient, company)
		+ unbilled_ambulance_trips(patient, company),
	)


def refuse_discharge_with_unbilled_charges(doc, method=None):
	"""Inpatient Record.validate: Healthcare refuses a discharge with unbilled services; the
	operation charges are Shifa's, so they are checked here."""
	if doc.status != "Discharged" or not doc.has_value_changed("status"):
		return
	if frappe.db.get_single_value("Healthcare Settings", "allow_discharge_despite_unbilled_services"):
		return
	package = frappe.db.get_value(
		"Patient Package", {"inpatient_record": doc.name, "invoiced": 0, "status": ("!=", "Cancelled")}, "surgery_package"
	)
	if package:
		frappe.throw(_("The surgery package is not billed yet: {0}").format(package), title=_("Unbilled Services"))
	unbilled = unbilled_charges_of_admission(doc.name)
	if unbilled:
		frappe.throw(
			_("The operation charges are not billed yet: {0}").format(", ".join(sorted({row.item_code for row in unbilled}))),
			title=_("Unbilled Services"),
		)
	from shifa.inpatient.icu import unbilled_ventilator_days_of_admission

	vent_days = unbilled_ventilator_days_of_admission(doc.name)
	if vent_days:
		frappe.throw(
			_("{0} ventilator day(s) are not billed yet").format(len(vent_days)),
			title=_("Unbilled Services"),
		)
