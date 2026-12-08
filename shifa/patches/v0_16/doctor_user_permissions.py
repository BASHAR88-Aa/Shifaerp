"""Doctors linked by "Add Staff" before this fix skipped Healthcare's normal save, so they had no
restriction to their own practitioner record and "My Patients Today" listed every doctor's
patients. Give them the restriction Healthcare gives on a normal save."""

import frappe


def execute():
	for practitioner, user in frappe.get_all(
		"Healthcare Practitioner", filters={"user_id": ("is", "set")}, fields=["name", "user_id"], as_list=True
	):
		if user in ("Administrator", "Guest") or not frappe.db.exists("User", user):
			continue
		frappe.permissions.add_user_permission("Healthcare Practitioner", practitioner, user)
