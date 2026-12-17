"""Haemodialysis: the isolation rule, machine bookings, the session flow, URR and Kt/V (Daugirdas II)
and billing, the week's sessions from the schedules and the board, with the Odoo suite's test
values."""

from datetime import timedelta

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import get_time, getdate, nowdate

from shifa.setup.specialty import DIALYSIS_ITEM, setup_specialty_clinics
from shifa.shifa.report.dialysis_board.dialysis_board import execute as dialysis_board
from shifa.specialty.dialysis import adequacy, generate_week, isolation_of, unbilled_dialysis_sessions
from shifa.tests.test_accounts import company, make_patient
from shifa.tests.test_dental import bill


def machine(isolation="Negative"):
	return frappe.get_doc(
		{"doctype": "Dialysis Machine", "machine_name": f"HD-{frappe.generate_hash(length=5)}", "isolation": isolation}
	).insert()


def dialysis_patient(dry_weight=70, hcv="Negative", schedule=None):
	patient = make_patient()
	frappe.get_doc(
		{
			"doctype": "Dialysis Patient",
			"patient": patient.name,
			"dry_weight": dry_weight,
			"vascular_access": "AV Fistula",
			"hbv_status": "Negative",
			"hcv_status": hcv,
			"hiv_status": "Negative",
			"schedule": schedule or [],
		}
	).insert()
	return patient


class TestDialysis(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_specialty_clinics()
		cls.clean = machine().name
		cls.hcv_machine = machine("HCV Positive").name

	def session(self, patient, **values):
		return frappe.get_doc({"doctype": "Dialysis Session", "patient": patient.name, "session_date": nowdate(), **values}).insert()

	def test_isolation_and_overlap(self):
		self.assertEqual(isolation_of("Positive", "Positive", "Negative"), "HBV Positive")
		self.assertEqual(isolation_of("Unknown", "Negative", "Negative"), "Negative")
		patient = dialysis_patient()
		hcv = dialysis_patient(hcv="Positive")
		self.assertEqual(frappe.db.get_value("Dialysis Patient", hcv.name, "isolation"), "HCV Positive")
		self.assertRaises(frappe.ValidationError, self.session, hcv, machine=self.clean, start_time="07:00:00")
		first = self.session(patient, machine=self.clean, start_time="07:00:00", duration=4)
		self.assertEqual(first.isolation, "Negative")
		self.assertRaises(frappe.ValidationError, self.session, patient, machine=self.clean, start_time="09:00:00")
		self.session(dialysis_patient(), machine=self.clean, start_time="11:30:00")
		self.session(hcv, machine=self.hcv_machine, start_time="07:00:00")
		# a schedule slot on the wrong machine is refused too
		self.assertRaises(frappe.ValidationError, dialysis_patient, 70, "Positive", [{"weekday": "Monday", "shift": "Morning (07:00)", "machine": self.clean}])

	def test_session_flow_adequacy_and_billing(self):
		patient = dialysis_patient(dry_weight=70)
		session = self.session(patient, duration=4)
		self.assertEqual(session.vascular_access, "AV Fistula")
		self.assertRaises(frappe.ValidationError, session.start)
		session.reload()
		session.machine = machine().name
		session.save()
		self.assertRaises(frappe.ValidationError, session.start)
		session.reload()
		session.pre_weight = 72.5
		session.save()
		self.assertAlmostEqual(session.uf_goal, 2.5)
		session.start()
		self.assertEqual(session.status, "On Dialysis")
		self.assertRaises(frappe.ValidationError, session.complete)
		session.reload()
		session.update({"post_weight": 70.3, "pre_urea": 150, "post_urea": 50})
		session.save()
		self.assertAlmostEqual(session.uf_achieved, 2.2, places=2)
		self.assertAlmostEqual(session.urr, 66.67, places=1)
		# Daugirdas II: -ln(0.3333 - 0.032) + (4 - 3.5 x 0.3333) x 2.2 / 70.3
		self.assertAlmostEqual(session.ktv, 1.29, places=2)
		self.assertTrue(session.adequate)
		self.assertEqual(adequacy(150, 160, 4, 2, 70), (0.0, 0.0, False))
		session.complete()
		self.assertAlmostEqual(frappe.db.get_value("Dialysis Patient", patient.name, "last_ktv"), 1.29, places=2)

		lines = unbilled_dialysis_sessions(patient.name, company())
		self.assertEqual([(l["service"], l["reference_name"], l["rate"]) for l in lines], [(DIALYSIS_ITEM[0], session.name, 100000)])
		invoice = bill(patient.name, lines)
		self.assertEqual(invoice.net_total, 100000)
		self.assertEqual(frappe.db.get_value("Dialysis Session", session.name, "invoiced"), 1)
		self.assertEqual(unbilled_dialysis_sessions(patient.name, company()), [])
		session.reload()
		self.assertRaises(frappe.ValidationError, session.cancel_session)

	def test_generate_week_and_board(self):
		monday = getdate(nowdate())
		monday -= timedelta(days=monday.weekday())
		patient = dialysis_patient(
			schedule=[
				{"weekday": "Monday", "shift": "Morning (07:00)", "machine": self.clean},
				{"weekday": "Wednesday", "shift": "Morning (07:00)", "machine": self.clean},
				{"weekday": "Friday", "shift": "Afternoon (16:00)", "machine": self.clean},
			]
		)
		names = generate_week(str(monday))
		sessions = [frappe.get_doc("Dialysis Session", n) for n in names]
		sessions = sorted((s for s in sessions if s.patient == patient.name), key=lambda s: s.session_date)
		self.assertEqual([getdate(s.session_date).weekday() for s in sessions], [0, 2, 4])
		self.assertEqual(get_time(sessions[0].start_time).hour, 7)
		self.assertEqual(sessions[0].machine, self.clean)
		again = [n for n in generate_week(str(monday)) if frappe.db.get_value("Dialysis Session", n, "patient") == patient.name]
		self.assertEqual(again, [])

		_columns, rows, _m, _c, summary = dialysis_board({"date": sessions[0].session_date})
		row = next(r for r in rows if r.machine == self.clean)
		self.assertEqual(row.morning_session, sessions[0].name)
		self.assertIn(patient.patient_name, row.morning)
		self.assertGreaterEqual(summary[0]["value"], 1)
