"""Surgical safety checklist and operative note, ESI triage and medico-legal emergency cases,
contract shares by service type and pre-approval, duty rosters, the night surcharge and
duplicate patient matching, purchase invoices for visiting doctors' shares."""

import frappe

from shifa.accounts.doctor_bills import setup_doctor_bills
from shifa.reception.duplicates import backfill_match_keys
from shifa.setup.emergency import setup_triage_and_medico_legal
from shifa.setup.patient_fields import setup_patient_fields
from shifa.setup.roster import setup_roster
from shifa.setup.surgery import setup_surgery


def execute():
	frappe.reload_doc("shifa", "doctype", "shifa_settings")
	for doctype in (
		"payer_contract_service_share", "payer_contract_approval_item", "payer_contract",
		"duty_roster_employee", "duty_roster",
	):
		frappe.reload_doc("shifa", "doctype", doctype)
	frappe.reload_doc("shifa", "print_format", "shifa_operation_report")
	for report in (
		"theatre_list", "medico_legal_register", "emergency_times", "contract_claims", "on_duty_now",
		"moh_monthly_statistics", "downtime_census",
	):
		frappe.reload_doc("shifa", "report", report)
	setup_surgery()
	setup_triage_and_medico_legal()
	setup_patient_fields()
	setup_roster()
	backfill_match_keys()
	setup_doctor_bills()
