"""Ambulance: the emergency trip from the call to the emergency record (an unknown patient gets the
emergency room's provisional file), the response, on-scene and transport times, the odometer and
the bill by type and kilometre, the dispatch rules, and a transfer out that opens no emergency
record, with the Odoo suite's test values."""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, now_datetime

from shifa.setup.support import SUPPORT_ITEMS, setup_support_services
from shifa.shifa.report.ambulance_board.ambulance_board import execute as ambulance_board
from shifa.support.ambulance import new_trip, unbilled_ambulance_trips
from shifa.tests.test_accounts import company, make_patient
from shifa.tests.test_dental import bill


class TestAmbulance(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_support_services()
		cls.driver = frappe.get_doc(
			{"doctype": "Employee", "first_name": f"سائق {frappe.generate_hash(length=4)}", "gender": "Male", "date_of_birth": "1990-01-01", "date_of_joining": "2020-01-01", "company": company()}
		).insert(ignore_permissions=True)
		cls.ambulance = frappe.get_doc(
			{
				"doctype": "Ambulance",
				"call_sign": f"T-AMB-{frappe.generate_hash(length=4)}",
				"ambulance_type": "Advanced Life Support (ALS)",
				"odometer": 1000,
				"driver": cls.driver.name,
			}
		).insert()

	def setUp(self):
		frappe.db.set_value("Ambulance", self.ambulance.name, "status", "Available")

	def trip(self, **values):
		return frappe.get_doc(
			{
				"doctype": "Ambulance Trip",
				"complaint": "ألم في الصدر",
				"pickup_address": "المنصور، بغداد",
				"ambulance": self.ambulance.name,
				"gcs": 13,
				"pulse": 120,
				"company": company(),
				**values,
			}
		).insert()

	def test_emergency_trip_kpis_emergency_record_and_bill(self):
		trip = self.trip(gender="Male", call_received=add_to_date(now_datetime(), minutes=-40))
		self.assertTrue(trip.name.startswith("AMB-"))
		self.assertIn("google.com/maps", trip.map_link)
		trip.dispatch()
		self.assertEqual(frappe.db.get_value("Ambulance", self.ambulance.name, "status"), "On Mission")
		self.assertEqual(trip.driver, self.driver.name)
		self.assertEqual(trip.odometer_start, 1000)
		# the ambulance cannot take a second trip nor go to maintenance
		self.assertRaises(frappe.ValidationError, self.trip().dispatch)
		self.assertRaises(frappe.ValidationError, frappe.get_doc("Ambulance", self.ambulance.name).set_status, "Maintenance")
		_c, rows, _m, _ch, _summary = ambulance_board()
		row = next(r for r in rows if r["ambulance"] == self.ambulance.name)
		self.assertEqual(row["trip"], trip.name)
		trip.on_scene()
		trip.transport()
		# the times as the crew pressed the buttons: called 40 min ago, dispatched 35, on scene 20,
		# left 10 min ago and arrived now
		frappe.db.set_value(
			"Ambulance Trip",
			trip.name,
			{
				"dispatched_on": add_to_date(trip.call_received, minutes=5),
				"on_scene_on": add_to_date(trip.call_received, minutes=20),
				"transporting_on": add_to_date(trip.call_received, minutes=30),
			},
		)
		trip.reload()
		trip.arrive()
		self.assertEqual(trip.dispatch_delay, 5)
		self.assertEqual(trip.response_time, 20)
		self.assertEqual(trip.scene_time, 10)
		self.assertGreaterEqual(trip.transport_time, 9)
		record = frappe.get_doc("Emergency Record", trip.emergency_record)
		self.assertEqual(record.arrival_mode, "Ambulance")
		self.assertTrue(record.patient.startswith("ER-"), "an unknown patient gets the provisional file")
		self.assertEqual(trip.patient, record.patient)
		self.assertTrue(frappe.db.exists("Comment", {"reference_name": record.name, "content": ("like", f"%{trip.name}%")}))
		trip.complete(1012)
		self.assertEqual(trip.distance, 12)
		self.assertEqual(frappe.db.get_value("Ambulance", self.ambulance.name, "status"), "Available")
		self.assertEqual(frappe.db.get_value("Ambulance", self.ambulance.name, "odometer"), 1012)
		lines = unbilled_ambulance_trips(trip.patient, company())
		self.assertEqual(lines[0]["service"], SUPPORT_ITEMS["ambulance_als_item"][0])
		self.assertEqual(lines[1]["qty"], 12)
		invoice = bill(trip.patient, lines)
		self.assertEqual(invoice.net_total, 50000 + 12 * 1000)
		self.assertEqual(unbilled_ambulance_trips(trip.patient, company()), [])

	def test_dispatch_rules_and_cancel(self):
		trip = self.trip(ambulance=None)
		self.assertRaises(frappe.ValidationError, trip.dispatch)
		frappe.get_doc("Ambulance", self.ambulance.name).set_status("Maintenance")
		trip.reload()
		trip.ambulance = self.ambulance.name
		trip.save()
		self.assertRaises(frappe.ValidationError, trip.dispatch)
		frappe.get_doc("Ambulance", self.ambulance.name).set_status("Available")
		trip.reload()
		trip.dispatch()
		trip.cancel_trip("بلاغ كاذب")
		self.assertEqual(trip.status, "Cancelled")
		self.assertEqual(frappe.db.get_value("Ambulance", self.ambulance.name, "status"), "Available")
		self.assertRaises(frappe.ValidationError, self.trip, gcs=2)

	def test_transfer_out_opens_no_emergency_record(self):
		patient = make_patient()
		trip = self.trip(
			trip_type="Transfer to Another Facility",
			destination_type="Other Facility",
			destination="مدينة الطب",
			patient=patient.name,
			billable=0,
		)
		trip.dispatch()
		trip.on_scene()
		trip.transport()
		trip.arrive()
		self.assertFalse(trip.emergency_record)
		trip.complete()
		self.assertFalse(trip.charges)
		self.assertEqual(unbilled_ambulance_trips(patient.name, company()), [])

	def test_discharge_trip_from_an_admission(self):
		# An admission's complaints are a table: the trip used to fail asking for a chief_complaint column.
		record = frappe.get_doc(
			{
				"doctype": "Inpatient Record",
				"patient": make_patient().name,
				"company": company(),
				"scheduled_date": frappe.utils.nowdate(),
				"chief_complaint": [{"complaint": self.complaint()}],
			}
		).insert(ignore_permissions=True)
		values = new_trip(inpatient_record=record.name)
		self.assertEqual(values["trip_type"], "Discharge Home")
		self.assertEqual(values["inpatient_record"], record.name)
		self.assertEqual(values["complaint"], self.complaint())

	def complaint(self):
		name = "ضيق نفس"
		if not frappe.db.exists("Complaint", name):
			frappe.get_doc({"doctype": "Complaint", "complaints": name}).insert(ignore_permissions=True)
		return name
