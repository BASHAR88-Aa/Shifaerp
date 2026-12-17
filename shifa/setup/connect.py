"""External connections: the WhatsApp templates with the Odoo suite's Arabic texts, the ZainCash and
Qi Card modes of payment with their settlement accounts, the video visit appointment type, and the
fields on the appointment and the practitioner. Idempotent: a template the hospital edited, an
account it chose and a setting it changed are kept."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from shifa.connect import whatsapp

ZAINCASH_MODE_OF_PAYMENT = "زين كاش"
QICARD_MODE_OF_PAYMENT = "كي كارد"
GATEWAYS = {
	# Shifa Settings field: (mode of payment, settlement account name)
	"zaincash_mode_of_payment": (ZAINCASH_MODE_OF_PAYMENT, "محفظة زين كاش"),
	"qicard_mode_of_payment": (QICARD_MODE_OF_PAYMENT, "حساب تسوية كي كارد"),
}
VIDEO_APPOINTMENT_TYPE = "زيارة فيديو"

# name, event, Meta template name, text (the Odoo suite's Arabic)
WHATSAPP_TEMPLATES = [
	(
		"تأكيد الموعد",
		whatsapp.APPOINTMENT_BOOKED,
		"appointment_confirmed",
		"مرحباً {patient}، تم تأكيد موعدك مع د. {doctor} بتاريخ {date}. رقم الحجز: {reference}. {hospital}",
	),
	(
		"تذكير بالموعد",
		whatsapp.APPOINTMENT_REMINDER,
		"appointment_reminder",
		"تذكير: {patient}، لديك موعد مع د. {doctor} بتاريخ {date}. يرجى الحضور قبل الموعد بـ 15 دقيقة. {hospital}",
	),
	(
		"نتائج التحاليل جاهزة",
		whatsapp.LAB_RESULTS_READY,
		"lab_result_ready",
		"مرحباً {patient}، نتائج تحاليلك ({reference}) جاهزة. يمكنك استلامها من المختبر أو مراجعة د. {doctor}. {hospital}",
	),
	(
		"الخروج من المستشفى",
		whatsapp.DISCHARGE,
		"patient_discharge",
		"الحمد لله على السلامة {patient}. نتمنى لك الشفاء التام. للمراجعة يرجى التواصل معنا. {hospital}",
	),
	(
		"تذكير التلقيح",
		whatsapp.VACCINATION_DUE,
		"vaccination_reminder",
		"تذكير: موعد تلقيح {patient} بتاريخ {date} ({reference}). يرجى إحضار بطاقة التلقيح. {hospital}",
	),
	(
		"رابط الزيارة المرئية",
		whatsapp.VIDEO_VISIT_LINK,
		"teleconsultation_link",
		"مرحباً {patient}، استشارتك المرئية مع د. {doctor} بتاريخ {date}. انضم من هاتفك في ذلك الوقت: {reference} {hospital}",
	),
]

CONNECT_FIELDS = {
	"Patient Appointment": [
		{
			"fieldname": "shifa_video_visit",
			"fieldtype": "Check",
			"label": "Video Visit",
			"insert_after": "appointment_type",
			"description": "The patient sees the doctor by video from home; a private room link is made when the visit is confirmed.",
		},
		{
			"fieldname": "shifa_video_url",
			"fieldtype": "Data",
			"label": "Video Room Link",
			"options": "URL",
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "shifa_video_visit",
			"depends_on": "shifa_video_visit",
		},
		{
			"fieldname": "shifa_call_started",
			"fieldtype": "Datetime",
			"label": "Call Started",
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "shifa_video_url",
			"depends_on": "shifa_call_started",
		},
		{
			"fieldname": "shifa_call_ended",
			"fieldtype": "Datetime",
			"label": "Call Ended",
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "shifa_call_started",
			"depends_on": "shifa_call_ended",
		},
		{
			"fieldname": "shifa_booked_online",
			"fieldtype": "Check",
			"label": "Booked Online",
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "shifa_call_ended",
			"depends_on": "shifa_booked_online",
		},
		{
			"fieldname": "shifa_booking_token",
			"fieldtype": "Data",
			"label": "Booking Token",
			"hidden": 1,
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "shifa_booked_online",
		},
		{
			"fieldname": "shifa_whatsapp_reminded",
			"fieldtype": "Check",
			"label": "WhatsApp Reminder Sent",
			"hidden": 1,
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "shifa_booking_token",
		},
	],
	"Healthcare Practitioner": [
		{
			"fieldname": "shifa_offers_telemedicine",
			"fieldtype": "Check",
			"label": "Offers Video Visits",
			"insert_after": "show_in_portal",
			"description": "Patients can book a video visit with this doctor, also from the public booking page.",
		},
	],
}


def setup_connections():
	if not frappe.db.exists("DocType", "WhatsApp Template"):
		return
	create_custom_fields(CONNECT_FIELDS, ignore_validate=True, update=True)
	setup_whatsapp_templates()
	setup_video_appointment_type()
	setup_gateway_modes_of_payment()


def setup_whatsapp_templates():
	for name, event, meta_name, body in WHATSAPP_TEMPLATES:
		if frappe.db.exists("WhatsApp Template", {"event": event}) or frappe.db.exists("WhatsApp Template", name):
			continue
		frappe.get_doc(
			{
				"doctype": "WhatsApp Template",
				"template_name": name,
				"event": event,
				"enabled": 1,
				"body": body,
				"meta_template_name": meta_name,
				"meta_language": "ar",
			}
		).insert(ignore_permissions=True)


def setup_video_appointment_type():
	if frappe.db.exists("DocType", "Appointment Type") and not frappe.db.exists("Appointment Type", VIDEO_APPOINTMENT_TYPE):
		doc = frappe.new_doc("Appointment Type")
		doc.appointment_type = VIDEO_APPOINTMENT_TYPE
		doc.default_duration = 15
		doc.color = "#7c3aed"
		doc.insert(ignore_permissions=True)


def setup_gateway_modes_of_payment():
	"""A Bank mode of payment per gateway, with a settlement account under each company's bank
	accounts, chosen in Shifa Settings unless the hospital chose its own."""
	for field, (mode, account_name) in GATEWAYS.items():
		if not frappe.db.exists("Mode of Payment", mode):
			frappe.get_doc({"doctype": "Mode of Payment", "mode_of_payment": mode, "type": "Bank", "enabled": 1}).insert(
				ignore_permissions=True
			)
		mop = frappe.get_doc("Mode of Payment", mode)
		added = False
		for company in frappe.get_all("Company", pluck="name"):
			if any(row.company == company for row in mop.accounts):
				continue
			account = settlement_account(company, account_name)
			if account:
				mop.append("accounts", {"company": company, "default_account": account})
				added = True
		if added:
			mop.save(ignore_permissions=True)
		if not frappe.db.get_single_value("Shifa Settings", field):
			frappe.db.set_single_value("Shifa Settings", field, mode)


def settlement_account(company, account_name):
	currency = frappe.get_cached_value("Company", company, "default_currency")
	existing = frappe.db.get_value("Account", {"company": company, "account_name": account_name, "is_group": 0}, "name")
	if existing:
		return existing
	parent = frappe.db.get_value("Account", {"company": company, "account_type": "Bank", "is_group": 1}, "name") or frappe.db.get_value(
		"Account", {"company": company, "account_type": "Bank", "is_group": 0}, "parent_account"
	)
	if not parent:
		return None
	return (
		frappe.get_doc(
			{
				"doctype": "Account",
				"account_name": account_name,
				"parent_account": parent,
				"company": company,
				"account_type": "Bank",
				"account_currency": currency,
				"is_group": 0,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)
