import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import nowdate

from shifa.inpatient.ward import _root_service_unit
from shifa.setup.inpatient import UNIT_TYPES, setup_inpatient
from shifa.setup.surgery import ANAESTHESIA_ITEM, setup_surgery
from shifa.surgery.charges import (
	ANAESTHESIA,
	CONSUMABLE,
	OPERATING_ROOM,
	get_healthcare_services_to_invoice,
	operation_charges,
	refuse_discharge_with_unbilled_charges,
	selling_rate,
)

THEATRE = UNIT_TYPES[-1][0]
ROOM_FEE = 300000
ANAESTHESIA_FEE = 250000


def set_price(item_code, rate):
	price_list = frappe.db.get_single_value("Selling Settings", "selling_price_list") or "Standard Selling"
	price = frappe.db.get_value("Item Price", {"item_code": item_code, "price_list": price_list})
	if price:
		frappe.db.set_value("Item Price", price, "price_list_rate", rate)
	else:
		frappe.get_doc(
			{"doctype": "Item Price", "item_code": item_code, "price_list": price_list, "price_list_rate": rate}
		).insert(ignore_permissions=True)


class TestSurgery(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_inpatient()
		setup_surgery()
		cls.company = frappe.db.get_value("Company", {}, "name")
		set_price(frappe.db.get_value("Healthcare Service Unit Type", THEATRE, "item"), ROOM_FEE)
		cls.theatre = (
			frappe.get_doc(
				{
					"doctype": "Healthcare Service Unit",
					"healthcare_service_unit_name": f"صالة {frappe.generate_hash(length=4)}",
					"is_group": 0,
					"parent_healthcare_service_unit": _root_service_unit(cls.company),
					"service_unit_type": THEATRE,
					"company": cls.company,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
		cls.template = (
			frappe.get_doc(
				{
					"doctype": "Clinical Procedure Template",
					"template": f"عملية {frappe.generate_hash(length=4)}",
					"item_code": f"SURG-{frappe.generate_hash(length=6)}",
					"item_group": "Services",
					"is_billable": 1,
					"rate": 1000000,
					"description": "test",
					"shifa_anaesthesia_fee": ANAESTHESIA_FEE,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
		cls.anaesthetist = cls.practitioner("مخدر")
		cls.surgeon = cls.practitioner("جراح")
		cls.consumable = frappe.db.get_value("Item", {"is_stock_item": 1, "disabled": 0}, "name")

	@classmethod
	def practitioner(cls, name):
		return (
			frappe.get_doc(
				{"doctype": "Healthcare Practitioner", "first_name": f"{name} {frappe.generate_hash(length=4)}", "status": "Active"}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def make_patient(self):
		return (
			frappe.get_doc({"doctype": "Patient", "first_name": f"عملية {frappe.generate_hash(length=4)}", "sex": "Female"})
			.insert(ignore_permissions=True)
			.name
		)

	def procedure(self, patient=None, **values):
		doc = frappe.get_doc(
			{
				"doctype": "Clinical Procedure",
				"patient": patient or self.make_patient(),
				"company": self.company,
				"procedure_template": self.template,
				"practitioner": self.surgeon,
				"service_unit": self.theatre,
				"start_date": nowdate(),
				**values,
			}
		)
		return doc

	def completed(self, **values):
		"""A completed operation with its charges, stored without the stock and status flow."""
		doc = self.procedure(**values)
		doc.status = "Completed"
		doc.docstatus = 1
		doc.set("shifa_surgery_charges", operation_charges(doc))
		doc.db_insert()
		for row in doc.shifa_surgery_charges:
			row.update({"parent": doc.name, "parenttype": doc.doctype, "parentfield": "shifa_surgery_charges"})
			row.db_insert()
		return doc

	def test_theatre_anaesthesia_and_consumables(self):
		doc = self.procedure(
			shifa_anaesthetist=self.anaesthetist,
			consume_stock=1,
			service_request="HSR-TEST",
			items=[{"item_code": self.consumable, "qty": 2, "uom": "Nos", "stock_uom": "Nos", "conversion_factor": 1, "transfer_qty": 2}],
		)
		charges = {row["charge_type"]: row for row in operation_charges(doc)}
		self.assertEqual(charges[OPERATING_ROOM]["rate"], ROOM_FEE)
		self.assertEqual(charges[ANAESTHESIA]["item_code"], ANAESTHESIA_ITEM)
		self.assertEqual(charges[ANAESTHESIA]["rate"], ANAESTHESIA_FEE)
		self.assertEqual(charges[ANAESTHESIA]["practitioner"], self.anaesthetist)
		self.assertEqual(charges[CONSUMABLE]["qty"], 2)
		self.assertEqual(charges[CONSUMABLE]["amount"], 2 * selling_rate(self.consumable))

	def test_no_anaesthetist_no_anaesthesia_fee(self):
		types = [row["charge_type"] for row in operation_charges(self.procedure())]
		self.assertEqual(types, [OPERATING_ROOM])

	def test_charges_reach_the_cashier(self):
		doc = self.completed(shifa_anaesthetist=self.anaesthetist)
		customer = frappe.db.get_value("Patient", doc.patient, "customer")
		rows = [
			row
			for row in get_healthcare_services_to_invoice(doc.patient, customer, self.company)
			if row.get("reference_type") == "Surgery Charge"
		]
		self.assertEqual(sorted(row["rate"] for row in rows), [ANAESTHESIA_FEE, ROOM_FEE])

	def test_discharge_waits_for_the_operation_bill(self):
		frappe.db.set_single_value("Healthcare Settings", "allow_discharge_despite_unbilled_services", 0)
		patient = self.make_patient()
		record = frappe.get_doc(
			{"doctype": "Inpatient Record", "patient": patient, "company": self.company, "scheduled_date": nowdate()}
		).insert(ignore_permissions=True)
		doc = self.completed(patient=patient, inpatient_record=record.name)

		record.status = "Discharged"
		self.assertRaises(frappe.ValidationError, refuse_discharge_with_unbilled_charges, record)

		for row in doc.shifa_surgery_charges:
			frappe.db.set_value("Surgery Charge", row.name, "invoiced", 1)
		refuse_discharge_with_unbilled_charges(record)

	def test_package_bills_one_price_and_extra_days(self):
		from frappe.utils import add_to_date, now_datetime

		from shifa.inpatient.ward import create_ward
		from shifa.surgery.packages import FREE

		ward_type = UNIT_TYPES[0][0]
		set_price(frappe.db.get_value("Healthcare Service Unit Type", ward_type, "item"), 75000)
		bed = create_ward(f"ردهة {frappe.generate_hash(length=4)}", ward_type, 1, self.company)["beds"][0]
		package = frappe.get_doc(
			{
				"doctype": "Surgery Package",
				"package_name": f"باكج {frappe.generate_hash(length=4)}",
				"procedure_template": self.template,
				"price": 2000000,
				"ward_type": ward_type,
				"included_days": 2,
			}
		).insert(ignore_permissions=True)
		self.assertTrue(frappe.db.exists("Item", package.item))

		patient = self.make_patient()
		record = frappe.get_doc(
			{"doctype": "Inpatient Record", "patient": patient, "company": self.company, "scheduled_date": nowdate(), "expected_length_of_stay": 3}
		).insert(ignore_permissions=True)
		record.admit(bed, add_to_date(now_datetime(), days=-3, hours=-1))
		self.completed(patient=patient, inpatient_record=record.name, shifa_anaesthetist=self.anaesthetist)
		patient_package = frappe.get_doc(
			{"doctype": "Patient Package", "patient": patient, "surgery_package": package.name, "price": 1800000}
		).insert(ignore_permissions=True)
		self.assertEqual(patient_package.status, "Quoted")
		patient_package.inpatient_record = record.name
		patient_package.save()
		self.assertEqual(patient_package.status, "Active")

		customer = frappe.db.get_value("Patient", patient, "customer")
		rows = get_healthcare_services_to_invoice(patient, customer, self.company)
		by_type = {}
		for row in rows:
			by_type.setdefault(row["reference_type"], []).append(row)

		self.assertEqual([r["rate"] for r in by_type["Patient Package"]], [1800000])
		self.assertTrue(all(r["discount_percentage"] == FREE for r in by_type["Surgery Charge"]))
		rent = by_type["Inpatient Occupancy"][0]
		days = rent["qty"]
		self.assertGreater(days, 2)
		# two of the days are in the package, the rest are billed
		self.assertAlmostEqual(rent["discount_percentage"], 2 / days * 100, places=4)

		# discharge waits for the package's bill
		record.status = "Discharged"
		self.assertRaises(frappe.ValidationError, refuse_discharge_with_unbilled_charges, record)

	def test_operating_room_booking_is_not_a_consultation(self):
		from shifa.surgery.booking import TEMPLATE, bill_operation_not_consultation

		booking = frappe.new_doc("Patient Appointment")
		booking.update({"patient": self.make_patient(), "practitioner": self.surgeon, "procedure_template": self.template})
		bill_operation_not_consultation(booking)
		self.assertEqual((booking.template_dt, booking.template_dn), (TEMPLATE, self.template))
		self.assertFalse(booking.invoiced)
		booking.procedure_template = None
		bill_operation_not_consultation(booking)
		self.assertFalse(booking.template_dt)

		# ordered by the doctor: the order bills the operation, the booking nothing
		ordered = frappe.new_doc("Patient Appointment")
		ordered.update({"procedure_template": self.template, "service_request": "HSR-TEST"})
		bill_operation_not_consultation(ordered)
		self.assertTrue(ordered.invoiced)

		# a plain visit keeps its consultation fee
		visit = frappe.new_doc("Patient Appointment")
		bill_operation_not_consultation(visit)
		self.assertFalse(visit.template_dt or visit.invoiced)

		# consumables of a booked operation are on Shifa's charges, Healthcare skips them
		doc = self.procedure(
			appointment="APP-TEST",
			consume_stock=1,
			invoice_separately_as_consumables=1,
			items=[{"item_code": self.consumable, "qty": 1, "uom": "Nos", "stock_uom": "Nos", "conversion_factor": 1, "transfer_qty": 1}],
		)
		self.assertIn(CONSUMABLE, [row["charge_type"] for row in operation_charges(doc)])
