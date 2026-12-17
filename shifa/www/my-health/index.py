import frappe
from frappe import _

from shifa.connect.booking import is_enabled
from shifa.portal import get_portal_data

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/my-health"
		raise frappe.Redirect
	context.no_breadcrumbs = 1
	context.title = _("My Health")
	context.data = get_portal_data()
	context.booking_open = is_enabled()
	return context
