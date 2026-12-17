"""Cashier shifts, clinic patient deposits, and intensive care (flowsheet, SOFA, ventilator days, ICU board)."""

import frappe

from shifa.setup.cashier import setup_cashier
from shifa.setup.icu import setup_icu


def execute():
	frappe.reload_doc("shifa", "doctype", "shifa_settings")
	for doctype in ("cashier_shift_total", "cashier_shift", "icu_flowsheet", "sofa_score", "icu_ventilator_day"):
		frappe.reload_doc("shifa", "doctype", doctype)
	frappe.reload_doc("shifa", "print_format", "shifa_cashier_shift")
	frappe.reload_doc("shifa", "report", "icu_board")
	setup_cashier()
	setup_icu()
