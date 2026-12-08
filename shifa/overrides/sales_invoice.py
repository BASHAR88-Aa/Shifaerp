import frappe
from frappe.utils import flt

from shifa.inpatient.bed_days import bed_days


def validate(doc, method=None):
	set_bed_days(doc)


def set_bed_days(doc):
	"""Bill each bed occupancy by the hospital's bed-day rule (Shifa Settings), matching the
	Inpatient Statement. Healthcare itself bills hours / 24."""
	changed = False
	for item in doc.items:
		if item.get("reference_dt") != "Inpatient Occupancy" or flt(item.qty) <= 0 or not item.get("reference_dn"):
			continue
		occupancy = frappe.db.get_value(
			"Inpatient Occupancy", item.reference_dn, ["check_in", "check_out", "left"], as_dict=True
		)
		if not occupancy or not occupancy.check_in:
			continue
		days = bed_days(occupancy.check_in, occupancy.check_out if occupancy.left else None)
		if days != flt(item.qty):
			item.qty = days
			changed = True
	if changed:
		doc.calculate_taxes_and_totals()
