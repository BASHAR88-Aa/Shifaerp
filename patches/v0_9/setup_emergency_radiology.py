import frappe

from shifa.setup.emergency import setup_emergency
from shifa.setup.radiology import setup_radiology


def execute():
	frappe.reload_doc("shifa", "doctype", "shifa_settings")
	setup_emergency()
	setup_radiology()
