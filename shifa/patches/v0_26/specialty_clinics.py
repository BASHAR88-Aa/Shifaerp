"""Specialty clinics: obstetrics (pregnancy file, antenatal visits, deliveries and newborns),
paediatrics (WHO growth measurements and charts, developmental milestones) and vaccinations
(vaccines, the Iraqi EPI schedule, the child's plan, the vaccination card)."""

import frappe

from shifa.setup.specialty import setup_specialty_clinics

DOCTYPES = (
	"pregnancy_risk_factor", "pregnancy_risk_factor_item", "antenatal_visit", "pregnancy",
	"delivery_newborn", "delivery_record",
	"growth_measurement", "developmental_milestone", "milestone_checklist_item", "milestone_checklist",
	"vaccine", "immunization_schedule_dose", "immunization_schedule", "vaccination",
)


def execute():
	for doctype in DOCTYPES:
		frappe.reload_doc("shifa", "doctype", doctype)
	for print_format in ("shifa_antenatal_card", "shifa_vaccination_card"):
		frappe.reload_doc("shifa", "print_format", print_format)
	setup_specialty_clinics()
