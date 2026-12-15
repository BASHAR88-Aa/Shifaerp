import frappe
from frappe import _

from shifa.owner import is_owner

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/owner"
		raise frappe.Redirect
	if not is_owner():
		raise frappe.PermissionError
	lang = frappe.db.get_single_value("System Settings", "language") or "ar"
	context.lang = lang
	context.labels = {
		key: _(key, lang=lang)
		for key in (
			"Hospital Today", "Revenue", "Cash Received", "Cash Boxes", "Patients", "Clinic Visits", "Emergency",
			"Admissions", "Discharges", "New Patients", "Inpatients Now", "Beds in Use", "Still Owed", "Patients Owe",
			"Contracts Owe", "Revenue by Service", "Top Doctors Today", "Last 7 Days", "Updated", "Open the System",
		)
	}
	return context
