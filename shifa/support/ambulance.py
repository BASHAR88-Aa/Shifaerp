"""Ambulance service: the ambulances with their type, crew, odometer and status; calls and trips from
the call to the ambulance back in service, with the response, on-scene and transport times; the
patient care record on the way; the emergency record opened when the patient arrives (an unknown
patient gets a provisional file, as the emergency room does); transfers and discharges home; and the
trip billed by the ambulance's type plus a fee per kilometre.

The rules are the Odoo suite's (hospital_ambulance)."""

from urllib.parse import quote_plus

import frappe
from frappe import _
from frappe.utils import get_datetime

ACTIVE = ("Dispatched", "On Scene", "Transporting", "Arrived")
EMERGENCY_CALL = "Emergency Call"
TRANSFER_IN = "Transfer from Another Facility"
THIS_HOSPITAL = "This Hospital"
# ambulance type -> Shifa Settings field of its trip item
TYPE_ITEM_FIELD = {
	"Basic Life Support (BLS)": "ambulance_bls_item",
	"Advanced Life Support (ALS)": "ambulance_als_item",
	"Patient Transport": "ambulance_transport_item",
}
# trip type -> where the ambulance goes
DESTINATION_OF = {
	"Transfer to Another Facility": "Other Facility",
	"Event Standby": "No Transport",
	"Discharge Home": "Home",
}


def minutes(start, end):
	return int((get_datetime(end) - get_datetime(start)).total_seconds() // 60) if start and end else 0


def map_link(address, landmark=None):
	query = ", ".join(x for x in (address, landmark) if x)
	return f"https://www.google.com/maps/search/?api=1&query={quote_plus(query)}" if query else None


def trip_charges(trip):
	"""The base fee by the ambulance's type and the distance driven, as Ambulance Trip Charge rows."""
	from shifa.surgery.charges import selling_rate

	rows = []
	item = frappe.db.get_single_value("Shifa Settings", TYPE_ITEM_FIELD.get(trip.ambulance_type, "ambulance_bls_item"))
	if item:
		rows.append({"charge_type": "Base Fee", "item_code": item, "qty": 1, "rate": selling_rate(item)})
	km_item = frappe.db.get_single_value("Shifa Settings", "ambulance_km_item")
	if km_item and trip.distance and trip.distance > 0:
		rows.append({"charge_type": "Distance Fee", "item_code": km_item, "qty": trip.distance, "rate": selling_rate(km_item)})
	for row in rows:
		row["amount"] = row["qty"] * row["rate"]
	return rows


def unbilled_ambulance_trips(patient, company):
	"""Rows for "Get Items From > Healthcare Services": the charges of completed billable trips."""
	charge = frappe.qb.DocType("Ambulance Trip Charge")
	trip = frappe.qb.DocType("Ambulance Trip")
	query = (
		frappe.qb.from_(charge)
		.join(trip)
		.on(charge.parent == trip.name)
		.select(charge.name, charge.item_code, charge.qty, charge.rate)
		.where(
			(charge.parenttype == "Ambulance Trip")
			& (trip.patient == patient)
			& (trip.status == "Completed")
			& (trip.billable == 1)
			& (charge.invoiced == 0)
		)
		.orderby(trip.call_received)
		.orderby(charge.idx)
	)
	if company:
		query = query.where(trip.company == company)
	return [
		{"service": row.item_code, "reference_type": "Ambulance Trip Charge", "reference_name": row.name, "qty": row.qty, "rate": row.rate}
		for row in query.run(as_dict=True)
	]


def create_emergency_record(trip):
	"""The patient handed over to the emergency room: an Emergency Record that arrived by ambulance
	(or referred, for a transfer in), with the complaint; an unknown patient gets the emergency
	room's provisional file from the trip's description."""
	values = {
		"doctype": "Emergency Record",
		"company": trip.company,
		"arrival_datetime": trip.arrived_on,
		"arrival_mode": "Ambulance" if trip.trip_type == EMERGENCY_CALL else "Referral",
		"chief_complaint": trip.complaint,
	}
	if trip.patient:
		values["patient"] = trip.patient
	else:
		values["patient_description"] = trip.patient_description or _("Unidentified - {0}").format(trip.name)
		values["gender"] = trip.gender
	record = frappe.get_doc(values)
	record.flags.ignore_permissions = True
	record.insert()
	record.add_comment("Comment", handover_note(trip))
	return record


def handover_note(trip):
	vitals = [
		(_("GCS (3-15)"), trip.gcs),
		(_("Blood Pressure"), f"{trip.systolic_bp}/{trip.diastolic_bp}" if trip.systolic_bp else None),
		(_("Pulse (bpm)"), trip.pulse),
		(_("Respiratory Rate"), trip.respiratory_rate),
		(_("SpO2 (%)"), trip.spo2),
		(_("Blood Sugar (mg/dL)"), trip.blood_sugar),
	]
	parts = [_("Patient handed over by the ambulance crew, trip {0} ({1}).").format(trip.name, trip.ambulance or "")]
	shown = [f"{label}: {value}" for label, value in vitals if value]
	if shown:
		parts.append(" - ".join(shown))
	if trip.care_given:
		parts.append(_("Care Given on the Way") + ": " + trip.care_given)
	return "<br>".join(parts)


@frappe.whitelist()
def new_trip(emergency_record: str | None = None, inpatient_record: str | None = None) -> dict:
	"""A transfer to another facility from the emergency room, or a transfer or discharge home of an
	inpatient."""
	frappe.has_permission("Ambulance Trip", "create", throw=True)
	if emergency_record:
		record = frappe.db.get_value("Emergency Record", emergency_record, ["patient", "company", "chief_complaint"], as_dict=True)
		trip_type, related = "Transfer to Another Facility", {}
	else:
		# An admission's complaints are a table (Healthcare's Complaint rows), not one field.
		record = frappe.db.get_value("Inpatient Record", inpatient_record, ["patient", "company"], as_dict=True)
		record.chief_complaint = ", ".join(
			frappe.get_all(
				"Patient Encounter Symptom",
				filters={"parenttype": "Inpatient Record", "parent": inpatient_record, "parentfield": "chief_complaint"},
				pluck="complaint",
			)
		)
		trip_type, related = "Discharge Home", {"inpatient_record": inpatient_record}
	return {
		"trip_type": trip_type,
		"destination_type": DESTINATION_OF[trip_type],
		"patient": record.patient,
		"company": record.company,
		"pickup_address": record.company,
		"complaint": record.chief_complaint,
		"priority": "Routine",
		**related,
	}
