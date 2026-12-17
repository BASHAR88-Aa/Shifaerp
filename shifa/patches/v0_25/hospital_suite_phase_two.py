"""Surgical safety checklist and operative note, ESI triage and medico-legal emergency cases."""

import frappe

from shifa.setup.emergency import setup_triage_and_medico_legal
from shifa.setup.surgery import setup_surgery


def execute():
	frappe.reload_doc("shifa", "print_format", "shifa_operation_report")
	for report in ("theatre_list", "medico_legal_register", "emergency_times"):
		frappe.reload_doc("shifa", "report", report)
	setup_surgery()
	setup_triage_and_medico_legal()
