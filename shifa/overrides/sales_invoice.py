import frappe
from frappe.utils import flt

from shifa.inpatient.bed_days import bed_days


def validate(doc, method=None):
	set_bed_days(doc)
	set_line_practitioners(doc)


# Where each billed service records its doctor.
PRACTITIONER_FIELDS = ("practitioner", "primary_practitioner", "healthcare_practitioner")


def practitioner_of(reference_dt, reference_dn):
	"""The doctor of the appointment, test or order a billed line comes from."""
	if not reference_dt or not reference_dn or not frappe.db.exists("DocType", reference_dt):
		return None
	meta = frappe.get_meta(reference_dt)
	for field in PRACTITIONER_FIELDS:
		df = meta.get_field(field)
		if df and df.options == "Healthcare Practitioner":
			return frappe.db.get_value(reference_dt, reference_dn, field)
	return None


def set_line_practitioners(doc):
	"""Lines billed through "Get Items From" or "Bill Consultation Fee" carried no doctor, so the
	Doctor Shares report left those services out."""
	for item in doc.items:
		if item.meta.has_field("practitioner") and not item.get("practitioner"):
			item.practitioner = practitioner_of(item.get("reference_dt"), item.get("reference_dn"))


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
