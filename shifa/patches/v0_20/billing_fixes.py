"""The "Emergency" visit type, a free follow-up within a week, and clinic tests after payment."""

import frappe

from shifa.setup.outpatient import setup_outpatient


def execute():
	frappe.reload_doc("shifa", "doctype", "shifa_settings")
	setup_outpatient()
	frappe.db.set_single_value("Shifa Settings", "outpatient_pay_first", 1)
