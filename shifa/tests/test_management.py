import json

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt, nowdate

from shifa.management import (
	CONSULTATIONS,
	OTHER,
	PHARMACY,
	RADIOLOGY,
	bed_occupancy_card,
	revenue_by_service_line,
)
from shifa.setup.outpatient import CONSULTATION_ITEM, setup_outpatient
from shifa.setup.radiology import EXAMS, setup_radiology
from shifa.shifa.report.hospital_overview.hospital_overview import execute as overview
from shifa.tests.test_accounts import make_patient

NUMBER_CARDS = ["Revenue This Month", "Unpaid Invoices", "Patients Today", "Emergency Visits Today", "Inpatients Now", "Bed Occupancy"]
CHARTS = ["Daily Revenue", "Daily Patient Visits", "Revenue by Service Line"]


def company():
	return frappe.db.get_value("Company", {}, "name")


def make_item(code, stock):
	if not frappe.db.exists("Item", code):
		frappe.get_doc(
			{"doctype": "Item", "item_code": code, "item_group": "Products" if frappe.db.exists("Item Group", "Products") else "All Item Groups", "stock_uom": "Nos", "is_stock_item": stock}
		).insert(ignore_permissions=True)
	return code


def invoice(rows):
	from shifa.accounts.payments import ensure_customer

	patient = make_patient()
	doc = frappe.get_doc(
		{
			"doctype": "Sales Invoice",
			"company": company(),
			"customer": ensure_customer(patient.name),
			"patient": patient.name,
			"posting_date": nowdate(),
			"due_date": nowdate(),
			"items": [{"item_code": code, "qty": 1, "rate": rate} for code, rate in rows],
		}
	)
	doc.insert(ignore_permissions=True)
	doc.submit()
	return doc


class TestManagement(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_outpatient()
		setup_radiology()

	def test_revenue_split_by_service_line(self):
		before = {line.line: line.amount for line in revenue_by_service_line(company(), nowdate(), nowdate())}
		xray = frappe.db.get_value("Observation Template", EXAMS[0][0], "item")
		syringe = make_item("_Test Syringe", 0)
		frappe.db.set_value("Item", syringe, "is_stock_item", 1)
		invoice([(CONSULTATION_ITEM, 25000), (xray, 40000), (make_item("_Test Paperwork", 0), 5000)])
		invoice([(syringe, 1000)])

		after = {line.line: line.amount for line in revenue_by_service_line(company(), nowdate(), nowdate())}
		gained = {line: flt(after[line] - before.get(line, 0)) for line in after}
		self.assertEqual(gained[CONSULTATIONS], 25000)
		self.assertEqual(gained[RADIOLOGY], 40000)
		self.assertEqual(gained[OTHER], 5000)
		self.assertEqual(gained[PHARMACY], 1000)

		_c, rows, _m, chart, summary = overview({"company": company(), "from_date": nowdate(), "to_date": nowdate()})
		self.assertAlmostEqual(sum(r["share"] for r in rows if r["amount"]), 100, delta=0.5)
		self.assertTrue(chart)
		totals = {s["label"]: s["value"] for s in summary}
		self.assertGreaterEqual(totals[frappe._("Revenue")], 71000)
		self.assertGreaterEqual(totals[frappe._("Owed by Patients")], 71000)

	def test_bed_occupancy_card(self):
		result = bed_occupancy_card(json.dumps({"company": company()}))
		self.assertEqual(result["fieldtype"], "Percent")
		self.assertTrue(0 <= result["value"] <= 100)

	def test_dashboard_pieces_load(self):
		from frappe.desk.desktop import get_desktop_page
		from frappe.desk.doctype.dashboard_chart.dashboard_chart import get as get_chart
		from frappe.desk.doctype.number_card.number_card import get_result

		for name in NUMBER_CARDS:
			card = frappe.get_doc("Number Card", name)
			if card.type == "Document Type":
				get_result(card.as_dict(), json.loads(card.filters_json) + [[card.document_type, "company", "=", company()]])
		from shifa.shifa.dashboard_chart_source.revenue_by_service_line.revenue_by_service_line import get as by_line

		for name in CHARTS:
			chart = frappe.get_doc("Dashboard Chart", name)
			if chart.chart_type == "Custom":
				result = by_line(chart_name=name, no_cache=1, filters={"company": company()})
			else:
				result = get_chart(chart=chart.as_json(), no_cache=1)
			self.assertIn("labels", result)

		page = get_desktop_page(json.dumps({"name": "Hospital Management", "title": "Hospital Management", "public": 1}))
		self.assertEqual(len(page["number_cards"]["items"]), len(NUMBER_CARDS))
		self.assertEqual(len(page["charts"]["items"]), len(CHARTS))
		self.assertTrue(frappe.db.exists("Sidebar", "Hospital Management"))
