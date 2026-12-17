"""CSSD: the set's way round (packed, sterilized, issued, returned), the daily Bowie-Dick test, failed
indicators, the recall of a cycle on a positive biological indicator listing the sets already
issued, sterile expiry and the set label, with the Odoo suite's test values."""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, nowdate

from shifa.setup.support import setup_support_services
from shifa.support.cssd import expire_sterile_sets, shifa_set_label


def instrument_set(name, items=None, method="Steam Autoclave"):
	return frappe.get_doc(
		{"doctype": "Instrument Set", "set_name": name, "sterilization_method": method, "items": items or []}
	).insert()


class TestCssd(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_support_services()
		cls.autoclave = frappe.get_doc(
			{"doctype": "Sterilizer", "sterilizer_name": f"AC {frappe.generate_hash(length=4)}", "sterilization_method": "Steam Autoclave"}
		).insert().name
		cls.theatre = frappe.db.get_value("Healthcare Service Unit", {"is_group": 0}, "name")

	def setUp(self):
		frappe.db.set_value("Sterilizer", self.autoclave, "last_bowie_dick", None)
		self.set_a = instrument_set("Set A", [{"instrument": "Forceps", "qty": 4}])
		self.set_b = instrument_set("Set B")

	def cycle(self, **values):
		return frappe.get_doc(
			{
				"doctype": "Sterilization Cycle",
				"sterilizer": self.autoclave,
				"sets": [{"instrument_set": s.name} for s in (self.set_a, self.set_b)],
				**values,
			}
		).insert()

	def bowie_dick(self):
		test = frappe.get_doc(
			{"doctype": "Sterilization Cycle", "sterilizer": self.autoclave, "program": "Bowie-Dick Test", "bowie_dick_result": "Passed"}
		).insert()
		test.release()

	def pack(self):
		for s in (self.set_a, self.set_b):
			s.reload()
			s.pack()

	def status(self, s):
		return frappe.db.get_value("Instrument Set", s.name, "status")

	def test_full_cycle_issue_return_and_label(self):
		self.assertEqual(self.set_a.instrument_count, 4)
		self.assertTrue(self.set_a.name.startswith("SET"))
		cycle = self.cycle(chemical_indicator="Passed")
		self.assertRaises(frappe.ValidationError, cycle.release)  # no Bowie-Dick today
		self.bowie_dick()
		self.assertEqual(getdate(frappe.db.get_value("Sterilizer", self.autoclave, "last_bowie_dick")), getdate(nowdate()))
		cycle.reload()
		self.assertRaises(frappe.ValidationError, cycle.release)  # sets not packed
		self.pack()
		cycle.reload()
		cycle.release()
		self.assertEqual(cycle.status, "Released for Use")
		self.assertEqual({self.status(self.set_a), self.status(self.set_b)}, {"Sterile"})
		self.set_a.reload()
		self.assertEqual(getdate(self.set_a.sterile_until), getdate(add_days(nowdate(), 30)))
		self.set_a.issue(self.theatre, "OR/0001")
		self.assertEqual(self.set_a.status, "Issued Out")
		self.assertRaises(frappe.ValidationError, self.set_a.issue, self.theatre)
		self.set_a.reload()
		self.set_a.return_set(0, "1 forceps missing")
		self.assertEqual(self.set_a.status, "Received Dirty")
		row = self.set_a.issues[0]
		self.assertFalse(row.returned_complete)
		self.assertEqual(row.sterilization_cycle, cycle.name)
		self.assertEqual(self.set_a.use_count, 1)
		label = shifa_set_label(self.set_b.name)
		self.assertTrue(label.barcode.startswith("data:image/svg+xml;base64,"))
		self.assertEqual(label.cycle, cycle.name)
		html = frappe.get_print("Instrument Set", self.set_b.name, "Shifa Instrument Set Label")
		self.assertIn(self.set_b.name, html)

	def test_failed_indicators_recall_and_method(self):
		self.bowie_dick()
		self.pack()
		failed = self.cycle(chemical_indicator="Failed")
		failed.release()
		self.assertEqual(failed.status, "Failed")
		self.assertEqual({self.status(self.set_a), self.status(self.set_b)}, {"Received Dirty"})
		self.pack()
		cycle = self.cycle(chemical_indicator="Passed", biological_indicator="Incubating")
		cycle.release()
		self.set_a.reload()
		self.set_a.issue(self.theatre, "OR/0002")
		cycle.reload()
		cycle.biological_indicator = "Positive (Fail)"
		cycle.save()
		cycle.reload()
		self.assertEqual(cycle.status, "Recalled")
		self.assertEqual(self.status(self.set_b), "Recalled")
		self.assertEqual(self.status(self.set_a), "Issued Out")
		self.assertIn("OR/0002", cycle.recall_report)
		self.assertTrue(frappe.db.exists("ToDo", {"reference_type": "Sterilization Cycle", "reference_name": cycle.name}))
		plasma = frappe.get_doc(
			{"doctype": "Sterilizer", "sterilizer_name": f"P {frappe.generate_hash(length=4)}", "sterilization_method": "Hydrogen Peroxide Plasma"}
		).insert()
		self.assertRaises(
			frappe.ValidationError,
			frappe.get_doc({"doctype": "Sterilization Cycle", "sterilizer": plasma.name, "sets": [{"instrument_set": self.set_a.name}]}).insert,
		)

	def test_sterile_expiry(self):
		self.bowie_dick()
		self.pack()
		self.cycle(chemical_indicator="Passed").release()
		frappe.db.set_value("Instrument Set", self.set_a.name, "sterile_until", add_days(nowdate(), -1))
		self.assertIn(self.set_a.name, expire_sterile_sets())
		self.assertEqual(self.status(self.set_a), "Sterility Expired")
		self.assertEqual(self.status(self.set_b), "Sterile")
