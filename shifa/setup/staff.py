"""Staff accounts: one ready role profile per hospital job, and a quick way to add a staff login.

Profiles use the roles ERPNext, HRMS and Marley Health already ship, so each screen keeps the
permissions those apps test. The hospital can still add or remove roles on a profile, or on a user."""

import secrets
import string

import frappe
from frappe import _
from frappe.utils import cint
from frappe.utils.password import update_password

# Profile name (Arabic, as staff see it) -> roles.
STAFF_PROFILES = {
	"موظف استقبال": ["Nursing User", "Sales User"],
	"كاشير": ["Accounts User", "Sales User"],
	"طبيب": ["Physician"],
	"ممرض": ["Nursing User"],
	"فني مختبر": ["Laboratory User"],
	"مسؤول المختبر": ["Laboratory User", "LabTest Approver"],
	"فني أشعة": ["Laboratory User", "Nursing User"],
	"طبيب أشعة": ["Physician", "LabTest Approver"],
	"صيدلاني": ["Stock User", "Accounts User", "Sales User", "Nursing User"],
	"أمين مخزن": ["Stock User", "Stock Manager", "Purchase User", "Item Manager"],
	"محاسب": ["Accounts User", "Accounts Manager", "Sales User", "Purchase User"],
	"موارد بشرية": ["HR User", "HR Manager"],
	"مدير المستشفى": [
		"Healthcare Administrator",
		"Physician",
		"Nursing User",
		"Laboratory User",
		"LabTest Approver",
		"Accounts User",
		"Accounts Manager",
		"Sales User",
		"Purchase User",
		"Stock User",
		"Stock Manager",
		"HR User",
		"HR Manager",
		"Report Manager",
	],
}

DOCTOR_PROFILES = ("طبيب", "طبيب أشعة")

# Jobs that work only in the hospital's own department screens. Their menus show those screens
# and nothing of ERPNext (Accounting, Stock, HR...), so a cashier opening an invoice stays in the
# Cashier menu instead of landing in Accounting with its chart of accounts and budgets. Only the
# navigation is limited: what each job may open is still decided by its roles.
OFFICE_JOBS = ("محاسب", "أمين مخزن", "موارد بشرية", "مدير المستشفى")
HOSPITAL_ONLY_JOBS = tuple(job for job in STAFF_PROFILES if job not in OFFICE_JOBS)
# Staff log in with a username; the email is only a placeholder. Frappe refuses the reserved
# ".invalid" domain for new users, so a ".local" one (never routed on the internet) is used.
STAFF_EMAIL_DOMAIN = "staff.shifa.local"

# Read access the jobs above need on hospital records that their stock roles do not open.
# Without these, a doctor cannot pick a medicine, reception cannot pick an appointment type,
# the cashier cannot pick the patient on an invoice, and nurses cannot pick a bed.
# role -> doctypes it may read
EXTRA_READ = {
	"Physician": [
		"Medication",
		"Lab Test Template",
		"Item",
		"Healthcare Settings",
		"Prescription Dosage",
		"Prescription Duration",
		"Dosage Form",
		"Observation Template",
		"Healthcare Service Unit Type",
		"Price List",
		# what the nurses gave of the doctor's medication orders
		"Inpatient Medication Entry",
	],
	"Nursing User": [
		"Appointment Type",
		"Practitioner Schedule",
		"Healthcare Settings",
		"Healthcare Service Unit Type",
		"Price List",
		"Medication",
		# Discharging a patient checks the stay's encounters and tests for unbilled ones; the
		# inpatient record also looks up its discharge summary.
		"Patient Encounter",
		"Lab Test",
		"Discharge Summary",
		# giving a ward patient their dose (Inpatient Medication Entry) looks up the medicine's item
		"Item",
	],
	"Accounts User": [
		"Patient",
		"Patient Appointment",
		"Patient Encounter",
		"Inpatient Record",
		"Healthcare Practitioner",
		"Healthcare Settings",
		"Lab Test Template",
		"Medication",
		# "Get Items From > Healthcare Services" on the invoice lists every unbilled
		# service of the patient, so the cashier reads these to bill them.
		"Lab Test",
		"Clinical Procedure",
		"Observation",
		"Service Request",
		"Medication Request",
		"Therapy Plan",
		"Therapy Session",
		"Emergency Record",
	],
	"Laboratory User": ["Healthcare Settings"],
	"Stock User": ["Batch", "Medication"],
	"Stock Manager": ["Batch"],
}

# role -> doctype -> rights beyond read. Healthcare gives the Discharge Summary to the System
# Manager only, so the doctor who discharges a patient could not write one; and the inpatient
# medication order to the nurses only, so the doctor could not order a ward patient's doses.
EXTRA_RIGHTS = {
	"Physician": {
		"Discharge Summary": ("write", "create", "submit", "cancel", "amend", "print"),
		"Inpatient Medication Order": ("write", "create", "submit", "cancel", "amend", "print"),
	},
}


def setup_staff_profiles():
	for profile, roles in STAFF_PROFILES.items():
		existing = [r for r in roles if frappe.db.exists("Role", r)]
		if frappe.db.exists("Role Profile", profile):
			# Keep what the hospital changed; only fill a profile that lost all its roles.
			doc = frappe.get_doc("Role Profile", profile)
			if doc.roles:
				continue
		else:
			doc = frappe.new_doc("Role Profile")
			doc.role_profile = profile
		doc.set("roles", [{"role": r} for r in existing])
		doc.flags.ignore_permissions = True
		doc.save()
	# Staff log in with a short username; many have no email.
	frappe.db.set_single_value("System Settings", "allow_login_using_user_name", 1)
	setup_staff_permissions()
	setup_module_profiles()


def setup_module_profiles():
	"""A Module Profile per hospital-only job that hides every module but Shifa's, given to the
	staff accounts of that job that have none. A profile the hospital already has is kept."""
	other_modules = frappe.get_all("Module Def", filters={"app_name": ("!=", "shifa")}, pluck="name")
	for job in HOSPITAL_ONLY_JOBS:
		if not frappe.db.exists("Module Profile", job):
			doc = frappe.new_doc("Module Profile")
			doc.module_profile_name = job
			doc.set("block_modules", [{"module": m} for m in other_modules])
			doc.insert(ignore_permissions=True)
	for user in frappe.get_all(
		"User",
		filters={"role_profile_name": ("in", HOSPITAL_ONLY_JOBS), "module_profile": ("is", "not set"), "enabled": 1},
		pluck="name",
	):
		doc = frappe.get_doc("User", user)
		doc.module_profile = doc.role_profile_name
		doc.flags.ignore_permissions = True
		doc.save()


def setup_staff_permissions():
	"""Idempotent: give each role in EXTRA_READ read and report access, keeping every rule already
	there. Report access is what lets a role run a query report built on the doctype (the cashier's
	Daily Outpatient Register reads Patient Appointment, the Inpatient Statement Inpatient Record)."""
	from frappe.permissions import setup_custom_perms

	changed = False
	rights = {
		(role, doctype): ()
		for role, doctypes in EXTRA_READ.items()
		for doctype in doctypes
	}
	for role, doctypes in EXTRA_RIGHTS.items():
		for doctype, extra in doctypes.items():
			rights[(role, doctype)] = extra
	for (role, doctype), extra in rights.items():
		if not frappe.db.exists("Role", role) or not frappe.db.exists("DocType", doctype):
			continue
		wanted = {"read": 1, "report": 1, **{right: 1 for right in extra}}
		if not frappe.get_meta(doctype).is_submittable:
			for right in ("submit", "cancel", "amend"):
				wanted.pop(right, None)
		setup_custom_perms(doctype)
		rule = frappe.db.get_value(
			"Custom DocPerm",
			{"parent": doctype, "role": role, "permlevel": 0, "if_owner": 0},
			["name", *wanted],
			as_dict=True,
		)
		if rule and all(rule.get(right) for right in wanted):
			continue
		if rule:
			frappe.db.set_value("Custom DocPerm", rule.name, wanted)
		else:
			frappe.get_doc(
				{
					"doctype": "Custom DocPerm",
					"parent": doctype,
					"parenttype": "DocType",
					"parentfield": "permissions",
					"role": role,
					"permlevel": 0,
					**wanted,
				}
			).insert(ignore_permissions=True)
		changed = True
	if changed:
		frappe.clear_cache()


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def job_query(doctype, txt, searchfield, start, page_len, filters):
	"""The hospital's jobs for "Add Staff Member", without ERPNext's own role profiles."""
	jobs = [job for job in STAFF_PROFILES if frappe.db.exists("Role Profile", job) and (txt or "") in job]
	return [(job,) for job in jobs[cint(start) : cint(start) + cint(page_len)]]


@frappe.whitelist()
def create_staff_user(full_name, username, role_profile, mobile=None, practitioner=None):
	"""Create a staff login and return its username and a first password to hand over once."""
	frappe.only_for(("System Manager",))
	username = (username or "").strip().lower()
	if not username or not all(ch.isascii() and (ch.isalnum() or ch in "._-") for ch in username):
		frappe.throw(_("Username must be English letters or numbers, for example ali.hassan"))
	if not frappe.db.exists("Role Profile", role_profile):
		frappe.throw(_("Unknown job: {0}").format(role_profile))
	if frappe.db.exists("User", {"username": username}):
		frappe.throw(_("Username {0} is already taken").format(username))
	if practitioner and role_profile in DOCTOR_PROFILES:
		linked = frappe.db.get_value("Healthcare Practitioner", practitioner, "user_id")
		if linked:
			frappe.throw(_("This doctor already has a login: {0}").format(linked))
	if mobile and frappe.db.exists("User", {"mobile_no": mobile}):
		frappe.throw(_("Another user already has this mobile: {0}").format(mobile))

	first_name, _sep, last_name = full_name.strip().partition(" ")
	user = frappe.new_doc("User")
	user.update(
		{
			"email": f"{username}@{STAFF_EMAIL_DOMAIN}",
			"username": username,
			"first_name": first_name,
			"last_name": last_name,
			"mobile_no": mobile,
			"user_type": "System User",
			"language": frappe.db.get_single_value("System Settings", "language") or "ar",
			"send_welcome_email": 0,
			"enabled": 1,
		}
	)
	_set_role_profile(user, role_profile)
	if role_profile in HOSPITAL_ONLY_JOBS and frappe.db.exists("Module Profile", role_profile):
		user.module_profile = role_profile
	user.flags.no_welcome_mail = True
	user.insert(ignore_permissions=True)

	if practitioner and role_profile in DOCTOR_PROFILES:
		# a normal save, so Healthcare limits the doctor to their own appointments and
		# records ("my patients") and runs its own checks
		doc = frappe.get_doc("Healthcare Practitioner", practitioner)
		doc.user_id = user.name
		doc.save(ignore_permissions=True)

	password = new_password()
	update_password(user.name, password, logout_all_sessions=True)
	return {"user": user.name, "login": username, "password": password}


@frappe.whitelist()
def reset_staff_password(user):
	"""Give a staff member a new password (when they forget theirs) and sign them out everywhere."""
	frappe.only_for(("System Manager",))
	if user in ("Administrator", "Guest"):
		frappe.throw(_("Change this password from the user's own settings"))
	password = new_password()
	update_password(user, password, logout_all_sessions=True)
	login = frappe.db.get_value("User", user, "username") or user
	return {"user": user, "login": login, "password": password}


def _set_role_profile(user, role_profile):
	# Version 16 lets a user hold several profiles; older versions hold one.
	if user.meta.has_field("role_profiles"):
		user.append("role_profiles", {"role_profile": role_profile})
	if user.meta.has_field("role_profile_name"):
		user.role_profile_name = role_profile
	user.set("roles", [{"role": r.role} for r in frappe.get_doc("Role Profile", role_profile).roles])


def new_password():
	alphabet = string.ascii_letters + string.digits
	while True:
		password = "".join(secrets.choice(alphabet) for _ in range(10))
		if any(c.isdigit() for c in password) and any(c.isupper() for c in password) and any(c.islower() for c in password):
			return password
