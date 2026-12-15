import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, flt, get_datetime, now_datetime, nowdate

from shifa.inpatient.bed_days import CALENDAR_DAYS, EXACT_HOURS, STARTED_24_HOURS, bed_days
from shifa.inpatient.deposit import collect_deposit
from shifa.inpatient.ward import create_ward
from shifa.setup.inpatient import UNIT_TYPES, setup_inpatient
from shifa.shifa.report.bed_occupancy.bed_occupancy import execute as bed_occupancy
from shifa.shifa.report.inpatient_statement.inpatient_statement import execute as statement

GENERAL_WARD = UNIT_TYPES[0][0]
DAILY_RATE = 50000


class TestInpatient(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_inpatient()
		item = frappe.db.get_value("Healthcare Service Unit Type", GENERAL_WARD, "item")
		price_list = frappe.db.get_single_value("Selling Settings", "selling_price_list")
		price = frappe.db.get_value("Item Price", {"item_code": item, "price_list": price_list})
		if price:
			frappe.db.set_value("Item Price", price, "price_list_rate", DAILY_RATE)
		else:
			frappe.get_doc(
				{"doctype": "Item Price", "item_code": item, "price_list": price_list, "price_list_rate": DAILY_RATE}
			).insert(ignore_permissions=True)
		cls.company = frappe.db.get_value("Company", {}, "name")

	def make_ward(self, beds=3):
		return create_ward(f"ردهة {frappe.generate_hash(length=4)}", GENERAL_WARD, beds, self.company)

	def admit(self, bed, days_ago=0):
		patient = frappe.get_doc(
			{"doctype": "Patient", "first_name": f"راقد {frappe.generate_hash(length=4)}", "sex": "Male"}
		).insert(ignore_permissions=True)
		record = frappe.get_doc(
			{"doctype": "Inpatient Record", "patient": patient.name, "company": self.company, "scheduled_date": nowdate(), "expected_length_of_stay": 3}
		).insert(ignore_permissions=True)
		check_in = add_to_date(now_datetime(), days=-days_ago, hours=-1)
		record.admit(bed, check_in)
		record.reload()
		return record

	def test_unit_types_bill_per_day(self):
		for unit_type, _item, kind in UNIT_TYPES:
			doc = frappe.get_doc("Healthcare Service Unit Type", unit_type)
			self.assertTrue(doc.item)
			if kind == "bed":
				self.assertEqual(doc.inpatient_occupancy, 1)
				self.assertEqual(doc.no_of_hours, 24)

	def test_create_ward_with_beds(self):
		ward = self.make_ward(4)
		self.assertEqual(len(ward["beds"]), 4)
		self.assertEqual(
			frappe.db.count("Healthcare Service Unit", {"parent_healthcare_service_unit": ward["ward"], "occupancy_status": "Vacant"}),
			4,
		)

	def test_ward_rejects_non_bed_type(self):
		self.assertRaises(frappe.ValidationError, create_ward, "صالة", UNIT_TYPES[-1][0], 2, self.company)

	def test_bed_day_rules(self):
		start = get_datetime("2026-12-06 10:00:00")
		end = get_datetime("2026-12-08 03:35:00")
		# the hospital's rule: every calendar day in the bed counts (6th, 7th, 8th)
		self.assertEqual(bed_days(start, end, CALENDAR_DAYS), 3)
		self.assertEqual(bed_days(start, add_to_date(start, hours=2), CALENDAR_DAYS), 1)
		self.assertEqual(bed_days(start, end, STARTED_24_HOURS), 2)
		self.assertEqual(bed_days(start, add_to_date(start, hours=25), STARTED_24_HOURS), 2)
		self.assertEqual(bed_days(start, add_to_date(start, hours=48), STARTED_24_HOURS), 2)
		self.assertEqual(bed_days(start, add_to_date(start, hours=36), EXACT_HOURS), 1.5)

	def test_calendar_days_is_the_default(self):
		self.assertEqual(frappe.db.get_single_value("Shifa Settings", "bed_day_rule"), CALENDAR_DAYS)

	def test_occupancy_report(self):
		ward = self.make_ward(3)
		record = self.admit(ward["beds"][0])
		_cols, rows, _m, chart, summary = bed_occupancy({"ward": ward["ward"]})
		self.assertEqual(len(rows), 3)
		occupied = [r for r in rows if r.occupied]
		self.assertEqual([r.inpatient_record for r in occupied], [record.name])
		self.assertEqual({s["label"]: s["value"] for s in summary}[frappe._("Occupancy %")], 33)
		self.assertTrue(chart)

	def test_deposit_and_statement_balance(self):
		ward = self.make_ward(1)
		record = self.admit(ward["beds"][0], days_ago=2)
		check_in = frappe.db.get_value("Inpatient Occupancy", {"parent": record.name}, "check_in")
		days = bed_days(check_in)  # 3 or 4 calendar days, depending on the time of day the test runs
		payment = collect_deposit(record.name, 100000, "Cash")
		self.assertEqual(frappe.db.get_value("Payment Entry", payment, "shifa_inpatient_record"), record.name)

		_cols, rows, _m, _c, summary = statement({"inpatient_record": record.name})
		bed = [r for r in rows if r.reference_doctype == "Healthcare Service Unit"][0]
		self.assertEqual(bed.qty, days)
		self.assertEqual(flt(bed.amount), days * DAILY_RATE)
		values = [s["value"] for s in summary]
		self.assertEqual(flt(values[0]), days * DAILY_RATE)  # bed days not invoiced
		self.assertEqual(flt(values[2]), 100000)  # deposits
		self.assertEqual(flt(values[3]), days * DAILY_RATE - 100000)  # balance due

	def test_invoice_bills_calendar_days(self):
		from shifa.overrides.sales_invoice import set_bed_days

		ward = self.make_ward(1)
		record = self.admit(ward["beds"][0])
		row = frappe.db.get_value("Inpatient Occupancy", {"parent": record.name}, "name")
		frappe.db.set_value(
			"Inpatient Occupancy",
			row,
			{"check_in": "2026-12-06 10:00:00", "check_out": "2026-12-08 03:35:00", "left": 1},
		)
		invoice = frappe.new_doc("Sales Invoice")
		invoice.append(
			"items", {"item_code": "x", "qty": 1.73, "rate": 1000, "reference_dt": "Inpatient Occupancy", "reference_dn": row}
		)
		invoice.append("items", {"item_code": "y", "qty": 0.5, "rate": 1000})
		invoice.calculate_taxes_and_totals = lambda: None
		set_bed_days(invoice)
		self.assertEqual(invoice.items[0].qty, 3)
		self.assertEqual(invoice.items[1].qty, 0.5)

	def test_no_deposit_after_discharge(self):
		ward = self.make_ward(1)
		record = self.admit(ward["beds"][0])
		frappe.db.set_value("Inpatient Record", record.name, "status", "Discharged")
		self.assertRaises(frappe.ValidationError, collect_deposit, record.name, 1000)

	def test_bed_cleaned_before_the_next_patient(self):
		from shifa.inpatient.cleaning import CLEANING, mark_bed_clean
		from shifa.setup.clearance import setup_bed_cleaning

		setup_bed_cleaning()
		frappe.db.set_single_value("Shifa Settings", "bed_cleaning", 1)
		bed, other = self.make_ward(2)["beds"]
		record = self.admit(bed)
		record.transfer(other, now_datetime(), leave_from=bed)
		self.assertEqual(frappe.db.get_value("Healthcare Service Unit", bed, "occupancy_status"), CLEANING)
		self.assertEqual(frappe.db.get_value("Healthcare Service Unit", other, "occupancy_status"), "Occupied")

		rows = {row.bed: row for row in bed_occupancy({"company": self.company, "status": CLEANING})[1]}
		self.assertTrue(rows[bed].cleaning)

		# not offered for the next admission until it is ready
		self.assertRaises(frappe.ValidationError, self.admit, bed)
		mark_bed_clean(bed)
		self.assertEqual(frappe.db.get_value("Healthcare Service Unit", bed, "occupancy_status"), "Vacant")
		self.admit(bed)
