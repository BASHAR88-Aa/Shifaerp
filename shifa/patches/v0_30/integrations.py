"""Phase twenty: Dhamani (the Health Insurance Authority) with eligibility checks and the electronic
claim file, laboratory analyzers, PACS (accession numbers, DICOM UIDs, worklist, reports) and the
AI assistant; their settings in Shifa Settings, everything off or manual until the hospital sets
it up."""

import frappe

from shifa.setup.integrations import setup_integrations

DOCTYPES = (
	"shifa_settings",
	"payer_contract",
	"dhamani_eligibility_check",
	"dhamani_claim_invoice",
	"dhamani_claim",
	"lab_analyzer_mapping",
	"lab_analyzer",
	"lab_analyzer_message",
	"imaging_modality",
	"ai_usage_log",
)


def execute():
	for doctype in DOCTYPES:
		frappe.reload_doc("shifa", "doctype", doctype)
	setup_integrations()
