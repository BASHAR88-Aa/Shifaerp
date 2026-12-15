import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import nowdate

from shifa.inpatient.ward import _root_service_unit
from shifa.setup.inpatient import UNIT_TYPES, setup_inpatient
from shifa.surgery.board import _hhmm, get_board


class TestOperatingRooms(IntegrationTestCase):
	def test_board_shows_each_theatre_and_stage(self):
		setup_inpatient()
		company = frappe.db.get_value("Company", {}, "name")
		theatre = frappe.get_doc(
			{
				"doctype": "Healthcare Service Unit",
				"healthcare_service_unit_name": f"صالة {frappe.generate_hash(length=4)}",
				"is_group": 0,
				"parent_healthcare_service_unit": _root_service_unit(company),
				"service_unit_type": UNIT_TYPES[4][0],
				"company": company,
			}
		).insert(ignore_permissions=True)
		patient = frappe.get_doc({"doctype": "Patient", "first_name": f"عملية {frappe.generate_hash(length=4)}", "sex": "Male"}).insert(
			ignore_permissions=True
		)
		surgeon = frappe.get_doc({"doctype": "Healthcare Practitioner", "first_name": f"جراح {frappe.generate_hash(length=4)}"}).insert(
			ignore_permissions=True
		)
		procedure = frappe.get_doc(
			{
				"doctype": "Clinical Procedure",
				"patient": patient.name,
				"company": company,
				"practitioner": surgeon.name,
				"service_unit": theatre.name,
				"start_date": nowdate(),
				"start_time": "08:30:00",
			}
		)
		procedure.flags.ignore_mandatory = True
		procedure.flags.ignore_validate = True
		procedure.insert(ignore_permissions=True)

		board = get_board()
		room = next(r for r in board["rooms"] if r["room"] == theatre.name)
		self.assertEqual([(o["time"], o["stage"], o["name"]) for o in room["operations"]], [("08:30", "Planned", procedure.name)])
		self.assertFalse(room["now"])

		procedure.db_set("status", "In Progress")
		room = next(r for r in get_board()["rooms"] if r["room"] == theatre.name)
		self.assertTrue(room["now"])

	def test_times_read_as_hours_and_minutes(self):
		self.assertEqual(_hhmm("9:05:00"), "09:05")
		self.assertEqual(_hhmm(None), "")
