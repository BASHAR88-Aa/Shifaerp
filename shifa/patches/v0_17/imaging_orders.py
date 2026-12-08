"""The encounter's own "Imaging Orders" table, and Marley's insurance fields put away."""

import frappe

from shifa.overrides.patient_encounter import setup_encounter_fields
from shifa.setup.forms import setup_form_layout


def execute():
	setup_encounter_fields()
	setup_form_layout()
	frappe.clear_cache()
