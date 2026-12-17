"""Data for the hospital home page: the departments the user can open, and today's numbers."""

import frappe
from frappe.utils import today

# (workspace, icon, tile colour, doctype the user must be able to read to see the tile)
DEPARTMENTS = [
	("Reception", "user-round-plus", "#0f766e", "Patient"),
	("Doctor Clinic", "stethoscope", "#0e7490", "Patient Encounter"),
	("Laboratory", "flask-conical", "#7c3aed", "Lab Test"),
	("Radiology", "scan-line", "#475569", "Observation"),
	("Emergency Room", "siren", "#dc2626", "Emergency Record"),
	("Wards", "bed", "#0d9488", "Inpatient Record"),
	("Pharmacy", "pill", "#16a34a", "Medication Request"),
	("Cashier", "receipt", "#d97706", "Sales Invoice"),
	("Support Services", "hand-helping", "#be123c", "Blood Request"),
	("Hospital Management", "chart-pie", "#1e3a8a", None),
]

ACTIVE_EMERGENCY = ["Registered", "Triaged", "In Treatment", "Awaiting Disposition"]


@frappe.whitelist()
def get_home():
	return {"departments": get_departments(), "stats": get_stats()}


def get_departments():
	roles = set(frappe.get_roles())
	departments = []
	for name, icon, color, doctype in DEPARTMENTS:
		if not frappe.db.exists("Workspace", name):
			continue
		if doctype and not frappe.has_permission(doctype, "read"):
			continue
		allowed = frappe.get_all("Has Role", filters={"parent": name, "parenttype": "Workspace"}, pluck="role")
		if allowed and not roles.intersection(allowed) and "System Manager" not in roles:
			continue
		departments.append({"label": name, "icon": icon, "color": color, "route": "/desk/" + frappe.scrub(name).replace("_", "-")})
	return departments


def get_stats():
	day = today()
	stats = []

	def add(label, doctype, filters, route):
		if frappe.has_permission(doctype, "read"):
			stats.append({"label": label, "value": frappe.db.count(doctype, filters), "route": route})

	add(
		"Patients Today",
		"Patient Appointment",
		{"appointment_date": day, "status": ["not in", ["Cancelled", "No Show"]]},
		"/desk/patient-appointment?appointment_date=" + day,
	)
	add(
		"Waiting For Doctor",
		"Patient Appointment",
		{"appointment_date": day, "status": "Checked In"},
		"/desk/patient-appointment?status=Checked%20In",
	)
	add("In Emergency Now", "Emergency Record", {"status": ["in", ACTIVE_EMERGENCY]}, "/desk/emergency-record")
	add("Inpatients Now", "Inpatient Record", {"status": "Admitted"}, "/desk/inpatient-record?status=Admitted")
	return stats
