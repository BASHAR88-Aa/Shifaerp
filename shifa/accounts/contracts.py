"""Split a patient's bill between the patient (cash) and the company or insurer that covers them.

The original draft invoice stays with the patient for their share, so Marley Health still marks
the appointments, tests and bed days on it as invoiced. A second draft invoice carries the
covered share to the contract's customer, to be claimed at the end of the month.
"""

import frappe
from frappe import _
from frappe.utils import flt

PATIENT_SHARE = "Patient Share"
CONTRACT_SHARE = "Contract Share"


@frappe.whitelist()
def split_for_contract(sales_invoice):
	invoice = frappe.get_doc("Sales Invoice", sales_invoice)
	invoice.check_permission("write")
	if invoice.docstatus != 0:
		frappe.throw(_("Only a draft invoice can be split"))
	if invoice.get("shifa_contract_role"):
		frappe.throw(_("This invoice is already split"))
	if not invoice.get("patient"):
		frappe.throw(_("This invoice has no patient"))

	contract = active_contract(invoice.patient, invoice.posting_date)
	discount = flt(contract.discount_percentage)
	patient_part = flt(contract.patient_share_percentage) / 100

	claim = frappe.copy_doc(invoice)
	claim.customer = contract.customer
	claim.customer_name = None
	claim.ref_practitioner = invoice.get("ref_practitioner")
	claim.shifa_payer_contract = contract.name
	claim.shifa_contract_role = CONTRACT_SHARE
	claim.set("payments", [])
	claim.is_pos = 0

	for own, theirs in zip(invoice.items, claim.items, strict=True):
		net_rate = flt(own.rate) * (1 - discount / 100)
		own.rate = flt(net_rate * patient_part, own.precision("rate"))
		theirs.rate = flt(net_rate - own.rate, theirs.precision("rate"))
		for row in (own, theirs):
			row.discount_percentage = 0
			row.discount_amount = 0
			row.price_list_rate = row.rate
		# Only the patient's invoice keeps the link to the service, so it is marked invoiced once.
		theirs.reference_dt = None
		theirs.reference_dn = None

	claim.set_missing_values()
	claim.insert()

	invoice.shifa_payer_contract = contract.name
	invoice.shifa_contract_role = PATIENT_SHARE
	invoice.shifa_contract_pair = claim.name
	invoice.save()
	claim.db_set("shifa_contract_pair", invoice.name)
	return {"patient_invoice": invoice.name, "contract_invoice": claim.name}


def active_contract(patient, date):
	name = frappe.db.get_value("Patient", patient, "shifa_payer_contract")
	if not name:
		frappe.throw(_("This patient is not linked to a contract"))
	contract = frappe.get_doc("Payer Contract", name)
	if not contract.is_active_on(date):
		frappe.throw(_("Contract {0} is not active on {1}").format(name, frappe.format(date, "Date")))
	return contract
