"""Pay the doctors who are not employees their share through a purchase invoice.

A doctor who is not on the payroll (a visiting consultant) is paid as a supplier: the Healthcare
Practitioner's Supplier gets one draft Purchase Invoice for the period's share from the Doctor
Shares report, as the Odoo module bills the doctor on settlement. The accountant checks and
submits it. A period already billed to the doctor is not billed again."""

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.utils import flt, getdate

from shifa.setup.outpatient import _service_uom

SHARE_ITEM = "حصة طبيب زائر"

BILL_FIELDS = {
	"Purchase Invoice": [
		{
			"fieldname": "shifa_practitioner",
			"fieldtype": "Link",
			"label": "Doctor Share Of",
			"options": "Healthcare Practitioner",
			"insert_after": "supplier_name",
			"read_only": 1,
			"search_index": 1,
		},
		{
			"fieldname": "shifa_share_from",
			"fieldtype": "Date",
			"label": "Share From",
			"insert_after": "shifa_practitioner",
			"read_only": 1,
			"depends_on": "shifa_practitioner",
		},
		{
			"fieldname": "shifa_share_to",
			"fieldtype": "Date",
			"label": "Share To",
			"insert_after": "shifa_share_from",
			"read_only": 1,
			"depends_on": "shifa_practitioner",
		},
	],
}


def setup_doctor_bills():
	"""Idempotent."""
	create_custom_fields(BILL_FIELDS, ignore_validate=True, update=True)
	if frappe.db.exists("Item", SHARE_ITEM) or not frappe.db.exists("Item Group", "Services"):
		return
	frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": SHARE_ITEM,
			"item_name": SHARE_ITEM,
			"item_group": "Services",
			"stock_uom": _service_uom(),
			"is_stock_item": 0,
			"is_sales_item": 0,
			"is_purchase_item": 1,
			"include_item_in_manufacturing": 0,
		}
	).insert(ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def make_doctor_purchase_invoices(company: str, from_date: str, to_date: str) -> dict:
	"""One draft Purchase Invoice per non-employee doctor with a Supplier and a share."""
	from shifa.shifa.report.doctor_shares.doctor_shares import get_lines, summarise

	frappe.has_permission("Purchase Invoice", "create", throw=True)
	setup_doctor_bills()
	from_date, to_date = getdate(from_date), getdate(to_date)
	lines = get_lines(frappe._dict(company=company, from_date=from_date, to_date=to_date))
	doctors = {
		d.name: d
		for d in frappe.get_all(
			"Healthcare Practitioner",
			filters={"name": ("in", list({line.practitioner for line in lines}) or [""])},
			fields=["name", "employee", "supplier"],
		)
	}
	result = frappe._dict(created=[], skipped=[])
	for row in summarise(lines):
		if flt(row.share) <= 0:
			continue
		doctor = doctors.get(row.practitioner) or frappe._dict()
		if doctor.employee:
			continue  # paid through payroll ("Post to Payroll")
		if not doctor.supplier:
			result.skipped.append({"name": row.practitioner_name, "reason": _("Not linked to a supplier")})
			continue
		if frappe.db.exists(
			"Purchase Invoice",
			{
				"shifa_practitioner": row.practitioner,
				"docstatus": ("<", 2),
				"shifa_share_from": ("<=", to_date),
				"shifa_share_to": (">=", from_date),
			},
		):
			result.skipped.append({"name": row.practitioner_name, "reason": _("Already billed for this period")})
			continue
		bill = frappe.get_doc(
			{
				"doctype": "Purchase Invoice",
				"company": company,
				"supplier": doctor.supplier,
				"posting_date": to_date,
				"bill_date": to_date,
				"set_posting_time": 1,
				"shifa_practitioner": row.practitioner,
				"shifa_share_from": from_date,
				"shifa_share_to": to_date,
				"remarks": _("Doctor share of {0} from {1} to {2}: {3} services").format(
					row.practitioner_name, frappe.format(from_date, "Date"), frappe.format(to_date, "Date"), row.services
				),
				"items": [
					{
						"item_code": SHARE_ITEM,
						"qty": 1,
						"rate": flt(row.share),
						"description": _("Doctor share {0} - {1}").format(
							frappe.format(from_date, "Date"), frappe.format(to_date, "Date")
						),
					}
				],
			}
		)
		bill.set_missing_values()
		bill.insert()
		result.created.append(bill.name)
	return result
