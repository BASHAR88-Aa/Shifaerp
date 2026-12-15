"""Ready-to-use outpatient clinic masters, so a new hospital can book on day one."""

import frappe

CONSULTATION_ITEM = "كشفية طبيب"
REGISTRATION_ITEM = "رسوم فتح ملف"

EMERGENCY_APPOINTMENT_TYPE = "طوارئ"

APPOINTMENT_TYPES = [
	# (name, duration in minutes, colour)
	("كشف جديد", 15, "#2490EF"),
	("مراجعة", 10, "#29CD42"),
	(EMERGENCY_APPOINTMENT_TYPE, 30, "#dc2626"),
]

# A visit's fee covers one free follow-up with the same doctor within a week, as Iraqi clinics do.
FREE_FOLLOW_UP_DAYS = 7
FREE_FOLLOW_UP_VISITS = 1


def setup_outpatient():
	"""Idempotent: safe to call on install, after the setup wizard, and from patches."""
	if not frappe.db.exists("Item Group", "Services"):
		# The ERPNext setup wizard has not run yet; it will call us again afterwards.
		return

	for item_code in (CONSULTATION_ITEM, REGISTRATION_ITEM):
		_ensure_service_item(item_code)

	for name, duration, color in APPOINTMENT_TYPES:
		if not frappe.db.exists("Appointment Type", name):
			doc = frappe.new_doc("Appointment Type")
			doc.appointment_type = name
			doc.default_duration = duration
			doc.color = color
			doc.insert(ignore_permissions=True)

	settings = frappe.get_single("Healthcare Settings")
	changed = False
	if not settings.op_consulting_charge_item:
		settings.op_consulting_charge_item = CONSULTATION_ITEM
		changed = True
	if settings.meta.has_field("registration_item") and not settings.registration_item:
		settings.registration_item = REGISTRATION_ITEM
		changed = True
	if settings.meta.has_field("default_appointment_type") and not settings.default_appointment_type:
		settings.default_appointment_type = APPOINTMENT_TYPES[0][0]
		changed = True
	if settings.meta.has_field("enable_free_follow_ups") and not settings.enable_free_follow_ups and not settings.valid_days:
		# never set up: a hospital that turned follow-ups off keeps its days and stays off
		settings.enable_free_follow_ups = 1
		settings.max_visits = FREE_FOLLOW_UP_VISITS
		settings.valid_days = FREE_FOLLOW_UP_DAYS
		changed = True
	if changed:
		settings.flags.ignore_mandatory = True
		settings.save(ignore_permissions=True)


def _ensure_service_item(item_code):
	if frappe.db.exists("Item", item_code):
		return
	item = frappe.new_doc("Item")
	item.item_code = item_code
	item.item_name = item_code
	item.item_group = "Services"
	item.stock_uom = _service_uom()
	item.is_stock_item = 0
	item.include_item_in_manufacturing = 0
	item.insert(ignore_permissions=True)


def _service_uom():
	for uom in ("Unit", "Nos"):
		if frappe.db.exists("UOM", uom):
			return uom
	return frappe.db.get_value("UOM", {}, "name")
