"""External connections: WhatsApp templates and the outgoing queue, online payment by ZainCash and Qi
Card with the Payment Link on invoices, the public booking page, and video visits; their settings
in Shifa Settings, all in test mode until the hospital enters its keys."""

import frappe

from shifa.setup.connect import setup_connections

DOCTYPES = ("whatsapp_template", "whatsapp_message", "online_payment_transaction", "vaccination", "shifa_settings")


def execute():
	for doctype in DOCTYPES:
		frappe.reload_doc("shifa", "doctype", doctype)
	setup_connections()
