"""Which ambulance is free: every ambulance with its status, crew and current trip (where it is going
and for how long it has been out), and the calls waiting for an ambulance."""

import frappe
from frappe import _
from frappe.utils import now_datetime

from shifa.support.ambulance import ACTIVE, minutes

STATUSES = ("Available", "On Mission", "Maintenance", "Out of Service")


def execute(filters=None):
	columns = [
		{"fieldname": "ambulance", "label": _("Ambulance"), "fieldtype": "Link", "options": "Ambulance", "width": 120},
		{"fieldname": "ambulance_type", "label": _("Ambulance Type"), "fieldtype": "Data", "width": 190},
		{"fieldname": "status", "label": _("Ambulance Status"), "fieldtype": "Data", "width": 120},
		{"fieldname": "crew", "label": _("Crew"), "fieldtype": "Data", "width": 220},
		{"fieldname": "trip", "label": _("Ambulance Trip"), "fieldtype": "Link", "options": "Ambulance Trip", "width": 140},
		{"fieldname": "trip_status", "label": _("Trip Status"), "fieldtype": "Data", "width": 110},
		{"fieldname": "priority", "label": _("Call Priority"), "fieldtype": "Data", "width": 80},
		{"fieldname": "pickup_address", "label": _("Pickup Address"), "fieldtype": "Data", "width": 200},
		{"fieldname": "minutes_out", "label": _("Minutes Out"), "fieldtype": "Int", "width": 100},
	]
	now = now_datetime()
	trips = {
		t.ambulance: t
		for t in frappe.get_all(
			"Ambulance Trip",
			filters={"status": ("in", ACTIVE)},
			fields=["name", "ambulance", "status", "priority", "pickup_address", "dispatched_on"],
		)
	}
	data = []
	counts = dict.fromkeys(STATUSES, 0)
	for amb in frappe.get_all(
		"Ambulance", filters={"disabled": 0}, fields=["name", "ambulance_type", "status", "driver_name"], order_by="name"
	):
		counts[amb.status] = counts.get(amb.status, 0) + 1
		crew = [amb.driver_name] + frappe.get_all(
			"Ambulance Crew", filters={"parent": amb.name, "parenttype": "Ambulance"}, pluck="employee_name", order_by="idx"
		)
		trip = trips.get(amb.name)
		data.append(
			{
				"ambulance": amb.name,
				"ambulance_type": _(amb.ambulance_type),
				"status": _(amb.status),
				"status_key": amb.status,
				"crew": ", ".join(c for c in crew if c),
				"trip": trip.name if trip else None,
				"trip_status": _(trip.status) if trip else None,
				"priority": _(trip.priority) if trip else None,
				"pickup_address": trip.pickup_address if trip else None,
				"minutes_out": minutes(trip.dispatched_on, now) if trip else None,
			}
		)
	waiting = frappe.db.count("Ambulance Trip", {"status": "Call Received"})
	summary = [
		{"label": _("Available"), "value": counts["Available"], "indicator": "Green", "datatype": "Int"},
		{"label": _("On Mission"), "value": counts["On Mission"], "indicator": "Blue", "datatype": "Int"},
		{"label": _("Maintenance"), "value": counts["Maintenance"] + counts["Out of Service"], "indicator": "Orange", "datatype": "Int"},
		{"label": _("Calls Waiting"), "value": waiting, "indicator": "Red" if waiting else "Grey", "datatype": "Int"},
	]
	return columns, data, None, None, summary
