import math

import frappe
from frappe.utils import cint, flt


def validate(doc, method=None):
	round_up_bed_days(doc)


def round_up_bed_days(doc):
	"""Bill a started bed day as a full day, matching the Inpatient Statement."""
	if not cint(frappe.db.get_single_value("Shifa Settings", "round_up_bed_days")):
		return
	changed = False
	for item in doc.items:
		if item.get("reference_dt") == "Inpatient Occupancy" and flt(item.qty) > 0:
			days = math.ceil(flt(item.qty) - 1e-6)
			if days != flt(item.qty):
				item.qty = days
				changed = True
	if changed:
		doc.calculate_taxes_and_totals()
