import frappe
from frappe import _
from healthcare.healthcare.doctype.patient_appointment.patient_appointment import (
	get_availability_data as healthcare_availability,
)


@frappe.whitelist()
def get_availability_data(date: str, practitioner: str, appointment: str | dict) -> dict:
	"""Healthcare's "no schedule" message named the doctor by record ID ("HLC-PRAC-2026-00004");
	name them as reception knows them."""
	try:
		return healthcare_availability(date, practitioner, appointment)
	except frappe.ValidationError as e:
		name = frappe.db.get_value("Healthcare Practitioner", practitioner, "practitioner_name")
		if not name or practitioner not in str(e):
			raise
		log = getattr(frappe.local, "message_log", None) or []
		frappe.local.message_log = [m for m in log if practitioner not in str(m)]
		frappe.throw(str(e).replace(practitioner, name), exc=type(e), title=_("Practitioner Schedule Not Found"))
