"""Stock settings a hospital pharmacy needs: batches with expiry dates, dispensed earliest-expiry first."""

import frappe


def setup_pharmacy():
	settings = frappe.get_single("Stock Settings")
	changed = False
	if settings.meta.has_field("enable_serial_and_batch_no_for_item") and not settings.enable_serial_and_batch_no_for_item:
		settings.enable_serial_and_batch_no_for_item = 1
		changed = True
	pick = settings.meta.get_field("pick_serial_and_batch_based_on")
	if pick and "Expiry" in (pick.options or "").split("\n") and settings.pick_serial_and_batch_based_on != "Expiry":
		settings.pick_serial_and_batch_based_on = "Expiry"
		changed = True
	if changed:
		settings.flags.ignore_mandatory = True
		settings.save(ignore_permissions=True)
