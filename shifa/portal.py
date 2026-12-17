"""Patient portal: a patient signs in with their mobile number and sees their appointments and results.

Reception gives the patient a login slip; there is no email step, because many patients have no email."""

import secrets
import string
from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import getdate, nowdate
from frappe.utils.password import update_password

from shifa.connect.booking import can_cancel
from shifa.connect.telemedicine import can_join

PATIENT_ROLE = "Patient"
# Placeholder email for patients without one. Frappe refuses the reserved ".invalid" domain for
# new users, so a ".local" one (never routed on the internet) is used.
PATIENT_EMAIL_DOMAIN = "patients.shifa.local"
RELEASED_OBSERVATION = ("Final", "Amended", "Corrected")
# doctype: print format the patient gets
RESULT_FORMATS = {
	"Lab Test": "Shifa Lab Result",
	"Observation": "Shifa Radiology Report",
	"Diagnostic Report": None,
}


@frappe.whitelist()
def create_portal_access(patient):
	"""Create (or reset) the patient's portal login. Returns the login and a new password to hand over once."""
	doc = frappe.get_doc("Patient", patient)
	doc.check_permission("write")
	if not (doc.mobile or doc.email):
		frappe.throw(_("Add the patient's mobile number first"))

	_patient_role_without_desk()
	user = doc.user_id if doc.user_id and frappe.db.exists("User", doc.user_id) else None
	if not user:
		user = _create_user(doc)
		doc.db_set("user_id", user)

	if doc.mobile:
		frappe.db.set_single_value("System Settings", "allow_login_using_mobile_number", 1)
	password = _new_password()
	update_password(user, password)
	return {"login": doc.mobile or doc.email, "password": password, "user": user}


def _create_user(patient):
	# Patient names are often Arabic, which an email cannot carry: build a placeholder from the mobile.
	local_part = "".join(ch for ch in (patient.mobile or "") if ch.isascii() and ch.isdigit()) or frappe.generate_hash(length=10)
	email = patient.email or f"patient-{local_part}@{PATIENT_EMAIL_DOMAIN}"
	clash = frappe.db.get_value("User", {"email": email}) or (
		patient.mobile and frappe.db.get_value("User", {"mobile_no": patient.mobile})
	)
	if clash:
		frappe.throw(_("Another user already has this email or mobile: {0}").format(clash))
	user = frappe.get_doc(
		{
			"doctype": "User",
			"email": email,
			"first_name": patient.first_name or patient.patient_name,
			"last_name": patient.last_name,
			"mobile_no": patient.mobile,
			"user_type": "Website User",
			"language": frappe.db.get_single_value("System Settings", "language") or "ar",
			"send_welcome_email": 0,
			"enabled": 1,
		}
	)
	user.append("roles", {"role": PATIENT_ROLE})
	user.flags.ignore_permissions = True
	user.flags.no_welcome_mail = True
	user.insert()
	return user.name


def _new_password():
	alphabet = string.ascii_letters + string.digits
	return "".join(secrets.choice(alphabet) for _ in range(10))


def patients_of(user=None):
	user = user or frappe.session.user
	if user == "Guest":
		return []
	return frappe.get_all("Patient", filters={"user_id": user}, fields=["name", "patient_name"], order_by="creation")


def get_portal_data(user=None):
	patients = patients_of(user)
	names = [p.name for p in patients] or [""]
	today = getdate(nowdate())

	appointments = frappe.get_all(
		"Patient Appointment",
		filters={"patient": ("in", names), "status": ("not in", ("Cancelled",))},
		fields=[
			"name", "patient_name", "appointment_date", "appointment_time", "practitioner_name", "department", "status",
			"invoiced", "duration", "appointment_datetime", "shifa_video_visit", "shifa_video_url", "shifa_call_ended",
		],
		order_by="appointment_date desc, appointment_time desc",
		limit=30,
	)
	upcoming = [a for a in appointments if getdate(a.appointment_date) >= today and a.status != "Closed"]
	upcoming.reverse()
	for a in upcoming:
		a.can_cancel = can_cancel(a)
		a.can_join = can_join(a)
	for a in appointments:
		if a not in upcoming:
			a.shifa_video_url = None  # a past room is not shown again
	past = [a for a in appointments if a not in upcoming][:10]

	results = []
	for row in frappe.get_all(
		"Lab Test",
		filters={"patient": ("in", names), "docstatus": 1},
		fields=["name", "patient_name", "lab_test_name", "result_date"],
		order_by="result_date desc",
		limit=30,
	):
		results.append(_result("Lab Test", row.name, row.patient_name, row.lab_test_name, row.result_date, _("Laboratory")))
	for row in frappe.get_all(
		"Observation",
		filters={
			"patient": ("in", names),
			"observation_category": "Imaging",
			"status": ("in", RELEASED_OBSERVATION),
			"docstatus": ("<", 2),
		},
		fields=["name", "patient_name", "observation_template", "preferred_display_name", "time_of_result", "modified"],
		order_by="modified desc",
		limit=30,
	):
		results.append(
			_result(
				"Observation", row.name, row.patient_name, row.preferred_display_name or row.observation_template,
				row.time_of_result or row.modified, _("Radiology"),
			)
		)
	for row in frappe.get_all(
		"Diagnostic Report",
		filters={"patient": ("in", names), "status": "Approved", "docstatus": ("<", 2)},
		fields=["name", "patient_name", "title", "reference_posting_date", "modified"],
		order_by="modified desc",
		limit=30,
	):
		results.append(
			_result("Diagnostic Report", row.name, row.patient_name, row.title or _("Laboratory Report"),
				row.reference_posting_date or row.modified, _("Laboratory"))
		)
	results.sort(key=lambda r: getdate(r.date) if r.date else today, reverse=True)
	return frappe._dict(patients=patients, upcoming=upcoming, past=past, results=results)


def _result(doctype, name, patient_name, title, date, kind):
	return frappe._dict(
		doctype=doctype, name=name, patient_name=patient_name, title=title, date=date, kind=kind,
		url=f"/my-health/result?doctype={quote(doctype)}&name={quote(name)}",
	)


def get_result_html(doctype, name, user=None):
	"""The printed result, only for the signed-in patient's own released results."""
	if doctype not in RESULT_FORMATS:
		raise frappe.PermissionError
	doc = frappe.get_doc(doctype, name)
	if doc.get("patient") not in {p.name for p in patients_of(user)}:
		raise frappe.PermissionError
	if not is_released(doc):
		frappe.throw(_("This result is not ready yet"), frappe.PermissionError)

	from frappe.www.printview import get_rendered_template

	# Only the print format itself, without the desk print preview around it.
	fmt = RESULT_FORMATS[doctype] or frappe.get_meta(doctype).default_print_format
	print_format = frappe.get_doc("Print Format", fmt) if fmt and frappe.db.exists("Print Format", fmt) else None
	frappe.flags.ignore_print_permissions = True
	try:
		return get_rendered_template(doc=doc, print_format=print_format, meta=frappe.get_meta(doctype), no_letterhead=0)
	finally:
		frappe.flags.ignore_print_permissions = False


def is_released(doc):
	if doc.doctype == "Lab Test":
		return doc.docstatus == 1
	if doc.doctype == "Observation":
		return doc.observation_category == "Imaging" and doc.status in RELEASED_OBSERVATION and doc.docstatus < 2
	if doc.doctype == "Diagnostic Report":
		return doc.status == "Approved" and doc.docstatus < 2
	return False


def setup_portal():
	"""Patients use the website portal only. A role made without a fixture gets desk access, which
	would turn every patient into a desk user, so switch it off and fix patients made before."""
	if not frappe.db.exists("Role", PATIENT_ROLE):
		return
	_patient_role_without_desk()
	for user in frappe.get_all("Has Role", filters={"role": PATIENT_ROLE, "parenttype": "User"}, pluck="parent"):
		if frappe.db.get_value("User", user, "user_type") == "System User":
			doc = frappe.get_doc("User", user)
			doc.flags.ignore_permissions = True
			doc.save()


def _patient_role_without_desk():
	if frappe.db.get_value("Role", PATIENT_ROLE, "desk_access"):
		frappe.db.set_value("Role", PATIENT_ROLE, "desk_access", 0)
		frappe.clear_cache()


def get_website_user_home_page(user):
	"""Patients land on their health page; any other website user keeps what other apps give them."""
	if frappe.db.get_value("User", user, "user_type") == "Website User" and PATIENT_ROLE in frappe.get_roles(user):
		return "my-health"
	for method in frappe.get_hooks("get_website_user_home_page"):
		if method != "shifa.portal.get_website_user_home_page":
			home_page = frappe.get_attr(method)(user)
			if home_page:
				return home_page
