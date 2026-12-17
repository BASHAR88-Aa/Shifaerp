"""Night and Friday surcharge on visit fees, as the hospital's Odoo module adds it.

A clinic consultation booked, or an emergency visit arriving, in the night window of Shifa Settings
(22:00 to 07:00 by default, the window may cross midnight) or on a Friday has its fee raised by the
surcharge percentage. Only the visit fee line is raised (the invoice line that bills the Patient
Appointment or the Emergency Record), once: the line keeps the percentage it was raised by.

Price categories (cash, staff, foreigners, companies) are not a separate master in Shifa: a price
list per category on the Customer / Customer Group and the Payer Contracts' discount and shares
cover them."""

from datetime import datetime, time

import frappe
from frappe.utils import cint, flt, get_datetime, get_time, getdate

APPOINTMENT = "Patient Appointment"
EMERGENCY = "Emergency Record"
FRIDAY = 4


def settings():
	def value(field):
		return frappe.db.get_single_value("Shifa Settings", field)

	return frappe._dict(
		percentage=flt(value("night_surcharge_percentage")),
		starts=get_time(str(value("night_starts") or "22:00:00")),
		ends=get_time(str(value("night_ends") or "07:00:00")),
		friday=cint(value("friday_surcharge")),
		consultations=cint(value("surcharge_consultations")),
		emergency=cint(value("surcharge_emergency")),
	)


def is_night_or_friday(moment, config=None):
	"""Friday (if ticked) or inside the night window; a window starting after it ends crosses
	midnight. The same window start and end means no night."""
	config = config or settings()
	moment = get_datetime(moment)
	if config.friday and moment.weekday() == FRIDAY:
		return True
	start, end, now = config.starts, config.ends, moment.time()
	if start == end:
		return False
	if start > end:
		return now >= start or now < end
	return start <= now < end


def visit_moment(reference_dt, reference_dn, config):
	if reference_dt == APPOINTMENT and config.consultations:
		values = frappe.db.get_value(APPOINTMENT, reference_dn, ["appointment_date", "appointment_time"], as_dict=True)
		if values and values.appointment_date:
			return datetime.combine(getdate(values.appointment_date), get_time(values.appointment_time or time()))
	if reference_dt == EMERGENCY and config.emergency:
		return frappe.db.get_value(EMERGENCY, reference_dn, "arrival_datetime")
	return None


def apply_surcharge(doc, method=None):
	"""Sales Invoice before_validate, on drafts."""
	if doc.docstatus != 0 or doc.get("is_return"):
		return
	config = settings()
	if config.percentage <= 0:
		return
	for item in doc.items:
		if flt(item.get("shifa_surcharge_percentage")) or not item.get("reference_dn"):
			continue
		if item.get("reference_dt") not in (APPOINTMENT, EMERGENCY):
			continue
		moment = visit_moment(item.reference_dt, item.reference_dn, config)
		if not moment or not is_night_or_friday(moment, config):
			continue
		factor = 1 + config.percentage / 100
		item.rate = flt(flt(item.rate) * factor, item.precision("rate"))
		if flt(item.get("price_list_rate")):
			item.price_list_rate = flt(flt(item.price_list_rate) * factor, item.precision("price_list_rate"))
		item.shifa_surcharge_percentage = config.percentage
