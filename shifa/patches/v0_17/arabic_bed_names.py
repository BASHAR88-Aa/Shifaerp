"""Beds made while the desk was in English are called "Bed 1"; name them like the others ("سرير 1")."""

import frappe
from frappe import _

ENGLISH = " - Bed "


def execute():
	lang = frappe.db.get_single_value("System Settings", "language") or "ar"
	word = _("Bed", lang=lang)
	if word == "Bed":
		return
	for unit in frappe.get_all(
		"Healthcare Service Unit",
		filters={"healthcare_service_unit_name": ("like", f"%{ENGLISH}%"), "is_group": 0},
		fields=["name", "healthcare_service_unit_name"],
	):
		new_unit_name = unit.healthcare_service_unit_name.replace(ENGLISH, f" - {word} ")
		new_name = unit.name.replace(unit.healthcare_service_unit_name, new_unit_name, 1)
		if frappe.db.exists("Healthcare Service Unit", new_name):
			continue
		frappe.db.set_value(
			"Healthcare Service Unit", unit.name, "healthcare_service_unit_name", new_unit_name, update_modified=False
		)
		frappe.rename_doc("Healthcare Service Unit", unit.name, new_name, force=True, show_alert=False)
