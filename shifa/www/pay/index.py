import frappe
from frappe import _

from shifa.connect.payments import page_context

no_cache = 1
sitemap = 0


def get_context(context):
	data = page_context(frappe.form_dict.get("ref"))
	if not data:
		raise frappe.PageDoesNotExistError
	context.no_breadcrumbs = 1
	context.title = _("Online Payment")
	context.data = data
	context.failed_start = bool(frappe.form_dict.get("error"))
	return context
