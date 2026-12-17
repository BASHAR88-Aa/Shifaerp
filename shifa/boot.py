"""Each staff job starts in, and stays in, its own department screen."""

import frappe

from shifa.setup.staff import HOSPITAL_ONLY_JOBS

# job -> the department sidebar (shell) it works in
JOB_SHELLS = {
	"موظف استقبال": "Reception",
	"كاشير": "Cashier",
	"طبيب": "Doctor Clinic",
	"ممرض": "Wards",
	"فني مختبر": "Laboratory",
	"مسؤول المختبر": "Laboratory",
	"فني أشعة": "Radiology",
	"طبيب أشعة": "Radiology",
	"صيدلاني": "Pharmacy",
	"مدير المستشفى": "Hospital Management",
}


def boot_session(bootinfo):
	# the AI assistant's buttons show only when it is switched on (shifa.connect.ai)
	bootinfo.shifa_ai_enabled = frappe.utils.cint(frappe.db.get_single_value("Shifa Settings", "ai_enabled"))
	job = frappe.db.get_value("User", frappe.session.user, "role_profile_name")
	if not job:
		return
	use_job_shell(bootinfo, JOB_SHELLS.get(job))
	if job in HOSPITAL_ONLY_JOBS:
		show_only_shifa_app(bootinfo)


def use_job_shell(bootinfo, shell):
	"""Frappe opens a record in the first department menu that lists its doctype, so a doctor
	opening an appointment landed in Reception's menu and a cashier's statement in Hospital
	Management's. What the job's own menu lists opens there."""
	sidebars = bootinfo.get("module_sidebars") or {}
	if not shell or shell not in sidebars:
		return
	canonical = bootinfo.get("canonical_shell")
	if not isinstance(canonical, dict):
		return
	for item in sidebars[shell].get("items") or []:
		kind, name = item.get("link_type"), item.get("link_to")
		if kind in canonical and name:
			canonical[kind][name] = shell


def show_only_shifa_app(bootinfo):
	"""The apps screen offered ERPNext and Marley Health to staff whose menus show only Shifa."""
	for app in bootinfo.get("app_data") or []:
		if app.get("app_name") not in ("shifa", "frappe"):
			app["on_apps_screen"] = 0
