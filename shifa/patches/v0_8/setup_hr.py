import frappe

from shifa.setup.hr import setup_hr


def execute():
	frappe.reload_doc("shifa", "doctype", "shifa_settings")
	settings = frappe.get_single("Shifa Settings")
	settings.employee_social_security_rate = settings.employee_social_security_rate or 5
	settings.employer_social_security_rate = settings.employer_social_security_rate or 12
	settings.flags.ignore_mandatory = True
	settings.save(ignore_permissions=True)
	setup_hr()
