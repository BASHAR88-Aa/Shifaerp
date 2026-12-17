import frappe
from frappe import _

from shifa.connect.booking import bookable_departments, bookable_practitioners, booking_by_token, is_enabled

no_cache = 1


def get_context(context):
	if not is_enabled():
		raise frappe.PageDoesNotExistError
	context.no_breadcrumbs = 1
	context.title = _("Book an Appointment")
	context.hospital = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
	done = frappe.form_dict.get("appointment")
	context.booking = booking_by_token(done, frappe.form_dict.get("token")) if done else None
	if done and not context.booking:
		raise frappe.PageDoesNotExistError
	context.departments = bookable_departments()
	context.practitioners = bookable_practitioners()
	return context
