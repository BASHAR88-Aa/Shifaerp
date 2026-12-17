"""Support services: blood bank (donors, donations with screening and components, units, requests
with compatible unit selection and crossmatch), CSSD (instrument sets, sterilizers, cycles and
recall), kitchen (diet types, diet orders, meal sheets) and ambulance (ambulances, trips with times
and patient care record), with their billing items, reports, labels and the diet fields."""

import frappe

from shifa.setup.support import setup_support_services

DOCTYPES = (
	"blood_donor_deferral", "blood_donor", "blood_donation", "blood_unit", "blood_crossmatch", "blood_request",
	"instrument_set_item", "instrument_set_issue", "instrument_set", "sterilizer", "sterilization_cycle_set",
	"sterilization_cycle", "diet_type", "diet_order", "meal_sheet_patient", "meal_sheet", "ambulance_crew",
	"ambulance", "ambulance_trip_charge", "ambulance_trip", "shifa_settings",
)


def execute():
	for doctype in DOCTYPES:
		frappe.reload_doc("shifa", "doctype", doctype)
	for print_format in ("shifa_instrument_set_label", "shifa_meal_sheet"):
		frappe.reload_doc("shifa", "print_format", print_format)
	for report in ("blood_stock", "kitchen_production", "ambulance_board"):
		frappe.reload_doc("shifa", "report", report)
	setup_support_services()
