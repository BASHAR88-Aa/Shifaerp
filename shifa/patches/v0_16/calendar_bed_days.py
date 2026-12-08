"""The hospital counts bed days by calendar day (in on the 6th, out on the 8th = 3 days).
This replaces the "Bill a Started Day as a Full Day" check."""

import frappe


def execute():
	frappe.db.set_single_value("Shifa Settings", "bed_day_rule", "Calendar Days")
	frappe.db.delete("Singles", {"doctype": "Shifa Settings", "field": "round_up_bed_days"})
