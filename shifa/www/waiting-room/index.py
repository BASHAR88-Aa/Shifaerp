import frappe
from frappe import _

from shifa.reception.queue import is_staff

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/waiting-room"
		raise frappe.Redirect
	if not is_staff():
		raise frappe.PermissionError
	context.no_header = 1
	context.department = frappe.form_dict.get("department") or ""
	# the screen speaks the hospital's language, whatever the TV's browser asks for
	lang = frappe.db.get_single_value("System Settings", "language") or "ar"
	context.lang = lang
	context.labels = {
		key: _(key, lang=lang)
		for key in ("Waiting Room", "With the doctor", "Next", "No patients waiting", "Please wait to be called")
	}
	return context
