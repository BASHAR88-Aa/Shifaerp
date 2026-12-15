"""Operations: the surgical team, the operation report, and the operating room, anaesthesia and
consumable charges added when an operation is completed."""

import frappe

from shifa.setup.surgery import setup_surgery


def execute():
	frappe.reload_doc("shifa", "doctype", "surgery_charge")
	frappe.reload_doc("shifa", "print_format", "shifa_operation_report")
	setup_surgery()
