"""Clearance ("براءة ذمة") before a patient leaves: an inpatient is discharged, or an emergency
patient goes home, only once their account is settled. A manager may let them leave with a
balance, and the record keeps who allowed it and why.

The balance is the patient's account: what their submitted bills left unpaid, less what they paid
in advance. An emergency visit not billed yet counts too, since its bill is made at the end."""

import frappe
from frappe import _
from frappe.utils import flt, fmt_money

MANAGER_ROLES = {"System Manager", "Accounts Manager", "Healthcare Administrator"}
# an emergency patient admitted to a ward settles at discharge from the ward; one who left
# without being seen or died is not held at the door
LEAVING = ("Discharged", "Transferred", "Referred to Clinic", "Left Against Medical Advice")


def is_required():
	return bool(frappe.db.get_single_value("Shifa Settings", "clearance_before_discharge"))


def is_manager(user=None):
	return bool(MANAGER_ROLES & set(frappe.get_roles(user)))


@frappe.whitelist()
def get_balance(patient: str, company: str) -> float:
	"""What the patient owes the hospital (negative: paid in advance)."""
	frappe.has_permission("Patient", "read", patient, throw=True)
	return patient_balance(patient, company)


def patient_balance(patient, company):
	"""Read from the ledger directly: the nurse who discharges may not open the customer."""
	customer = frappe.db.get_value("Patient", patient, "customer")
	if not customer:
		return 0.0
	gle = frappe.qb.DocType("GL Entry")
	balance = (
		frappe.qb.from_(gle)
		.select(frappe.query_builder.functions.Sum(gle.debit - gle.credit))
		.where(
			(gle.party_type == "Customer")
			& (gle.party == customer)
			& (gle.company == company)
			& (gle.is_cancelled == 0)
		)
		.run()
	)
	return flt(balance[0][0] if balance else 0)


def check_clearance(doc, owed, unbilled=None):
	"""Refuse to let the patient leave while they owe, unless a manager approved it on the record."""
	if not is_required() or (flt(owed) <= 0 and not unbilled):
		return
	if doc.get("shifa_leave_with_balance"):
		if not is_manager():
			frappe.throw(_("Only a manager can let a patient leave with an unpaid balance"), frappe.PermissionError)
		if not doc.get("shifa_balance_approved_by"):
			doc.shifa_balance_approved_by = frappe.session.user
		return

	currency = frappe.get_cached_value("Company", doc.company, "default_currency")
	reasons = []
	if flt(owed) > 0:
		reasons.append(_("The patient owes {0}.").format(fmt_money(owed, currency=currency)))
	if unbilled:
		reasons.append(_("Not billed yet: {0}.").format(", ".join(unbilled)))
	reasons.append(
		_("Settle the account at the cashier first, or a manager ticks \"Leave With Balance\" on this record.")
	)
	frappe.throw(" ".join(reasons), title=_("No Clearance"))


def inpatient_record(doc, method=None):
	"""Inpatient Record.validate: discharge needs clearance."""
	if doc.status != "Discharged" or (not doc.is_new() and doc.get_db_value("status") == "Discharged"):
		return
	check_clearance(doc, patient_balance(doc.patient, doc.company))


def emergency_record(doc, method=None):
	"""Emergency Record.validate: closing the visit with the patient going home needs clearance."""
	if doc.status != "Closed" or doc.disposition not in LEAVING or doc.is_new():
		return
	if doc.get_db_value("status") == "Closed":
		return
	unbilled = []
	if doc.consultation_item and not doc.invoiced and not _billed(doc):
		unbilled.append(_("the emergency visit"))
	check_clearance(doc, patient_balance(doc.patient, doc.company), unbilled)


def _billed(doc):
	return frappe.db.exists(
		"Sales Invoice Item", {"reference_dt": doc.doctype, "reference_dn": doc.name, "docstatus": 1}
	)
