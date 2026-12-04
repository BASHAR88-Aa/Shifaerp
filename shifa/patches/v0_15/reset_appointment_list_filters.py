import frappe
from frappe.model.utils.user_settings import clear_user_settings_cache


def execute():
	"""The appointments list remembered Healthcare's "status = Open" filter, which hides every
	booked (Scheduled) appointment. Forget the saved filters so the list opens on what's coming up."""
	frappe.db.delete("__UserSettings", {"doctype": "Patient Appointment"})
	clear_user_settings_cache("Patient Appointment")
