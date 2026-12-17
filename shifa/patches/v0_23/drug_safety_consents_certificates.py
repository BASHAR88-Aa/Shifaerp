"""Drug safety checks, consent forms and medical certificates."""

import frappe

from shifa.setup.clinical_documents import setup_clinical_documents
from shifa.setup.drug_safety import setup_drug_safety


def execute():
	for doctype in ("drug_interaction", "consent_template", "patient_consent", "medical_certificate"):
		frappe.reload_doc("shifa", "doctype", doctype)
	frappe.reload_doc("shifa", "print_format", "shifa_patient_consent")
	frappe.reload_doc("shifa", "print_format", "shifa_medical_certificate")
	setup_drug_safety()
	setup_clinical_documents()
