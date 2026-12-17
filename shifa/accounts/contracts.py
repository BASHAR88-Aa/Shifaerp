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
PATIENT_PARTY_FIELDS = (
	"contact_person", "contact_display", "contact_mobile", "contact_phone", "contact_email",
	"customer_address", "address_display", "shipping_address_name", "shipping_address",
	"dispatch_address_name", "dispatch_address", "territory", "customer_group",
)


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
	shares = patient_shares(contract, invoice)

	claim = frappe.copy_doc(invoice)
	claim.customer = contract.customer
	claim.customer_name = None
	# The patient's contact and address were copied too; ERPNext refuses them on the company's
	# invoice ("Contact does not belong to ..."), so the company's own are filled in below.
	for field in PATIENT_PARTY_FIELDS:
		if claim.meta.has_field(field):
			claim.set(field, None)
	claim.ref_practitioner = invoice.get("ref_practitioner")
	claim.shifa_payer_contract = contract.name
	claim.shifa_contract_role = CONTRACT_SHARE
	claim.set("payments", [])
	claim.is_pos = 0

	for own, theirs in zip(invoice.items, claim.items, strict=True):
		net_rate = flt(own.rate) * (1 - discount / 100)
		own.rate = flt(net_rate * shares[own.idx] / 100, own.precision("rate"))
		theirs.rate = flt(net_rate - own.rate, theirs.precision("rate"))
		for row in (own, theirs):
			row.discount_percentage = 0
			row.discount_amount = 0
			row.price_list_rate = row.rate
		# Only the patient's invoice keeps the link to the service, so it is marked invoiced once.
		theirs.reference_dt = None
		theirs.reference_dn = None

	claim.set_missing_values()
	# What the insurer's claim file needs: the visit's ICD-10 diagnoses, its date, the doctor's licence
	# and the eligibility reference (shifa.connect.dhamani).
	from shifa.connect.dhamani import fill_claim_details

	fill_claim_details(claim)
	claim.insert()

	invoice.shifa_payer_contract = contract.name
	invoice.shifa_contract_role = PATIENT_SHARE
	invoice.shifa_contract_pair = claim.name
	invoice.save()
	claim.db_set("shifa_contract_pair", invoice.name)
	return {"patient_invoice": invoice.name, "contract_invoice": claim.name}


def patient_shares(contract, invoice):
	"""Line idx -> the patient's share % of that line, by the service type's own share when the
	contract has one. Refuses when a line needs the company's pre-approval and the invoice has no
	approval number."""
	shares, needs_approval = contract_lines(contract, invoice)
	if needs_approval and not (invoice.get("shifa_approval_number") or "").strip():
		frappe.throw(
			_("Contract {0} requires a pre-approval number for: {1}. Enter the Approval Number on the invoice first.").format(
				frappe.bold(contract.name), ", ".join(frappe.bold(n) for n in needs_approval)
			),
			title=_("Pre-approval Required"),
		)
	return shares


def contract_lines(contract, invoice):
	"""(line idx -> patient share %, names of the lines that need the company's pre-approval)."""
	from shifa.management import item_service_lines, service_line

	lines = item_service_lines()
	shares, needs_approval = {}, []
	for item in invoice.items:
		row = frappe._dict(
			reference_dt=item.get("reference_dt"),
			item_code=item.item_code,
			item_group=item.get("item_group") or frappe.get_cached_value("Item", item.item_code, "item_group"),
			is_stock_item=frappe.get_cached_value("Item", item.item_code, "is_stock_item"),
		)
		share, approval = contract.service_rule(service_line(row, lines))
		shares[item.idx] = share
		if approval or contract.item_requires_approval(row.item_code, row.item_group):
			needs_approval.append(item.item_name or item.item_code)
	return shares, needs_approval


def active_contract(patient, date):
	name = frappe.db.get_value("Patient", patient, "shifa_payer_contract")
	if not name:
		frappe.throw(_("This patient is not linked to a contract"))
	contract = frappe.get_doc("Payer Contract", name)
	if not contract.is_active_on(date):
		frappe.throw(_("Contract {0} is not active on {1}").format(name, frappe.format(date, "Date")))
	return contract
