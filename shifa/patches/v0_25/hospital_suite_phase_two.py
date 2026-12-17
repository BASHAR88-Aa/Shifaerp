"""Surgical safety checklist and operative note, ESI triage and medico-legal emergency cases,
contract shares by service type and pre-approval."""

import frappe

from shifa.setup.emergency import setup_triage_and_medico_legal
from shifa.setup.patient_fields import setup_patient_fields
from shifa.setup.surgery import setup_surgery


def execute():
	for doctype in ("payer_contract_service_share", "payer_contract_approval_item", "payer_contract"):
		frappe.reload_doc("shifa", "doctype", doctype)
	frappe.reload_doc("shifa", "print_format", "shifa_operation_report")
	for report in ("theatre_list", "medico_legal_register", "emergency_times", "contract_claims"):
		frappe.reload_doc("shifa", "report", report)
	setup_surgery()
	setup_triage_and_medico_legal()
	setup_patient_fields()
