"""Specialty clinics, second part: dental (FDI chart, treatment plans and estimate, procedure
catalogue), ophthalmology (eye examination, glasses prescription), physiotherapy on Marley's therapy
plan and session (pain, range of motion, modalities, missed and remaining sessions) and
haemodialysis (patient profile, machines by isolation, sessions with URR and Kt/V, the board)."""

import frappe

from shifa.setup.specialty import setup_specialty_clinics

DOCTYPES = (
	"dental_tooth_condition", "dental_chart", "dental_procedure", "dental_treatment_plan_item",
	"dental_treatment_plan", "eye_examination", "physiotherapy_modality", "therapy_session_modality",
	"missed_therapy_session", "dialysis_machine", "dialysis_complication", "dialysis_session_complication",
	"dialysis_schedule_slot", "dialysis_observation", "dialysis_patient", "dialysis_session", "shifa_settings",
)


def execute():
	for doctype in DOCTYPES:
		frappe.reload_doc("shifa", "doctype", doctype)
	for print_format in ("shifa_dental_estimate", "shifa_glasses_prescription"):
		frappe.reload_doc("shifa", "print_format", print_format)
	frappe.reload_doc("shifa", "report", "dialysis_board")
	setup_specialty_clinics()
