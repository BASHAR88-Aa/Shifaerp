import frappe

from shifa.portal import get_result_html

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/my-health"
		raise frappe.Redirect
	try:
		context.result_html = get_result_html(frappe.form_dict.doctype, frappe.form_dict.name)
	except (frappe.PermissionError, frappe.DoesNotExistError):
		frappe.local.flags.redirect_location = "/my-health"
		raise frappe.Redirect
	return context
