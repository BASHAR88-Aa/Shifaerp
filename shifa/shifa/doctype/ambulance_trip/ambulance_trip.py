"""An ambulance call and trip: dispatch (an available ambulance, its crew and odometer), on scene,
transporting, arrived (the emergency record is opened for a patient brought to this hospital),
completed (the ambulance back in service, its odometer updated, the trip's charges set), or
cancelled; with the response, on-scene and transport times and the patient care record."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, now_datetime

from shifa.support.ambulance import (
	ACTIVE,
	EMERGENCY_CALL,
	THIS_HOSPITAL,
	TRANSFER_IN,
	create_emergency_record,
	map_link,
	minutes,
	trip_charges,
)


class AmbulanceTrip(Document):
	def validate(self):
		if not self.company:
			self.company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value(
				"Global Defaults", "default_company"
			)
		if self.inpatient_record and not self.patient:
			self.patient = frappe.db.get_value("Inpatient Record", self.inpatient_record, "patient")
		self.map_link = map_link(self.pickup_address, self.landmark)
		if cint(self.gcs) and not 3 <= cint(self.gcs) <= 15:
			frappe.throw(_("GCS must be between 3 and 15."))
		if cint(self.odometer_end):
			if cint(self.odometer_end) < cint(self.odometer_start):
				frappe.throw(_("The odometer at the end must not be lower than at the start."))
			self.distance = cint(self.odometer_end) - cint(self.odometer_start)
		self.set_kpis()
		self.check_ambulance_busy()
		if self.status == "Completed":
			self.set_charges()

	def set_kpis(self):
		self.dispatch_delay = minutes(self.call_received, self.dispatched_on)
		self.response_time = minutes(self.call_received, self.on_scene_on)
		self.scene_time = minutes(self.on_scene_on, self.transporting_on)
		self.transport_time = minutes(self.transporting_on, self.arrived_on)

	def check_ambulance_busy(self):
		if not self.ambulance or self.status not in ACTIVE:
			return
		other = frappe.db.get_value(
			"Ambulance Trip", {"ambulance": self.ambulance, "status": ("in", ACTIVE), "name": ("!=", self.name)}
		)
		if other:
			frappe.throw(_("{0} is already on another trip ({1}).").format(self.ambulance, other), title=_("Ambulance Busy"))

	def set_charges(self):
		if any(row.invoiced for row in self.charges):
			return
		self.set("charges", trip_charges(self) if self.billable else [])

	def move(self, states, status, stamp):
		self.check_permission("write")
		if self.status not in states:
			frappe.throw(_("This action is not possible on {0} in its current status.").format(self.name))
		self.status = status
		if stamp:
			self.set(stamp, now_datetime())

	@frappe.whitelist()
	def dispatch(self):
		self.move(["Call Received"], "Dispatched", "dispatched_on")
		if not self.ambulance:
			frappe.throw(_("Please select an ambulance to dispatch."))
		ambulance = frappe.get_doc("Ambulance", self.ambulance)
		if ambulance.status != "Available":
			frappe.throw(_("{0} is not available.").format(self.ambulance))
		self.ambulance_type = ambulance.ambulance_type
		if not self.driver:
			self.driver = ambulance.driver
		if not self.crew:
			for row in ambulance.crew:
				self.append("crew", {"employee": row.employee, "employee_name": row.employee_name, "crew_role": row.crew_role})
		if not cint(self.odometer_start):
			self.odometer_start = ambulance.odometer
		self.save()
		frappe.db.set_value("Ambulance", self.ambulance, "status", "On Mission")
		return self.status

	@frappe.whitelist()
	def on_scene(self):
		self.move(["Dispatched"], "On Scene", "on_scene_on")
		self.save()
		return self.status

	@frappe.whitelist()
	def transport(self):
		self.move(["On Scene"], "Transporting", "transporting_on")
		self.save()
		return self.status

	@frappe.whitelist()
	def arrive(self):
		self.move(["Transporting"], "Arrived", "arrived_on")
		if self.destination_type == THIS_HOSPITAL and self.trip_type in (EMERGENCY_CALL, TRANSFER_IN) and not self.emergency_record:
			record = create_emergency_record(self)
			self.emergency_record = record.name
			self.patient = record.patient
		self.save()
		return self.status

	@frappe.whitelist()
	def complete(self, odometer_end: int | None = None):
		self.move(["Arrived", "On Scene"], "Completed", "completed_on")
		if odometer_end:
			self.odometer_end = cint(odometer_end)
		self.save()
		if self.ambulance:
			ambulance = frappe.db.get_value("Ambulance", self.ambulance, ["status", "odometer"], as_dict=True)
			values = {}
			if cint(self.odometer_end) > cint(ambulance.odometer):
				values["odometer"] = cint(self.odometer_end)
			if ambulance.status == "On Mission":
				values["status"] = "Available"
			if values:
				frappe.db.set_value("Ambulance", self.ambulance, values)
		return self.status

	@frappe.whitelist()
	def cancel_trip(self, reason: str | None = None):
		was = self.status
		self.move(["Call Received", "Dispatched", "On Scene"], "Cancelled", None)
		self.cancel_reason = reason or self.cancel_reason
		self.save()
		if was != "Call Received" and self.ambulance and frappe.db.get_value("Ambulance", self.ambulance, "status") == "On Mission":
			frappe.db.set_value("Ambulance", self.ambulance, "status", "Available")
		return self.status

	def on_trash(self):
		if any(row.invoiced for row in self.charges):
			frappe.throw(_("This trip is already billed."))

