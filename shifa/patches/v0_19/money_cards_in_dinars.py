"""The money cards (collected today, revenue, unpaid) showed "L 0.00": with no currency of their
own they fell back to a guess. They show Iraqi dinars, the hospital's base currency."""

import frappe

from shifa.setup.install import BASE_CURRENCY

CARDS = ("Collected Today", "Revenue This Month", "Unpaid Invoices")


def execute():
	for card in CARDS:
		if frappe.db.exists("Number Card", card) and not frappe.db.get_value("Number Card", card, "currency"):
			frappe.db.set_value("Number Card", card, "currency", BASE_CURRENCY, update_modified=False)
