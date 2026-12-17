"""Payment Entries and the cashier's shift (Cashier Shift).

A receipt or a refund made by a user who has an open shift is linked to that shift, so the shift
knows what went into and out of the drawer. With "Require an Open Cashier Shift" in Shifa Settings,
a patient's cash payment or refund is refused until the user opens a shift. A payment of a closed
shift can only be cancelled by an accounts manager: the shift was counted with it."""

import frappe
from frappe import _

SHIFT_PAYMENT_TYPES = ("Receive", "Pay")
SHIFT_FIELD = "shifa_cashier_shift"


def link_to_shift(doc, method=None):
	"""Payment Entry.validate: link a receipt or refund to the open shift of the user making it."""
	if doc.payment_type not in SHIFT_PAYMENT_TYPES or doc.docstatus == 2 or not doc.meta.has_field(SHIFT_FIELD):
		return
	if doc.get("_action") == "update_after_submit":
		return
	from shifa.shifa.doctype.cashier_shift.cashier_shift import open_shift_of, require_shift

	current = doc.get(SHIFT_FIELD)
	if current and frappe.db.get_value("Cashier Shift", current, "status") == "Open":
		return
	shift = open_shift_of(frappe.session.user)
	doc.set(SHIFT_FIELD, shift)
	if (
		not shift
		and doc.docstatus == 1
		and doc.party_type == "Customer"
		and is_cash(doc.mode_of_payment)
		and require_shift()
	):
		frappe.throw(
			_("Open your cashier shift before receiving or refunding cash (Cashier > Cashier Shift)."),
			title=_("No Open Cashier Shift"),
		)


def refuse_cancel_in_closed_shift(doc, method=None):
	"""Payment Entry.before_cancel."""
	shift = doc.get(SHIFT_FIELD)
	if not shift or frappe.db.get_value("Cashier Shift", shift, "status") != "Closed":
		return
	from shifa.shifa.doctype.cashier_shift.cashier_shift import is_manager

	if not is_manager():
		frappe.throw(
			_("This payment belongs to the closed cashier shift {0}. Only an accounts manager can cancel it.").format(shift),
			title=_("Shift Closed"),
		)


def is_cash(mode_of_payment):
	if not mode_of_payment:
		return True  # no mode of payment: ERPNext treats it as cash
	return frappe.get_cached_value("Mode of Payment", mode_of_payment, "type") == "Cash"


def shift_payments(shift):
	"""Submitted payments of a shift, each with the amount and currency that moved through the drawer:
	what went into the cash box for a receipt, what left it for a refund."""
	rows = frappe.get_all(
		"Payment Entry",
		filters={SHIFT_FIELD: shift, "docstatus": 1},
		fields=[
			"name",
			"posting_date",
			"creation",
			"payment_type",
			"mode_of_payment",
			"party_type",
			"party",
			"party_name",
			"paid_amount",
			"received_amount",
			"paid_from_account_currency",
			"paid_to_account_currency",
			"reference_no",
		],
		order_by="creation asc",
	)
	for row in rows:
		if row.payment_type == "Receive":
			row.amount, row.currency = row.received_amount, row.paid_to_account_currency
		else:
			row.amount, row.currency = row.paid_amount, row.paid_from_account_currency
		row.is_cash = 1 if is_cash(row.mode_of_payment) else 0
	return rows


def shifa_shift_payments(shift):
	"""For the shift's closing report print (a jinja method in hooks)."""
	return shift_payments(shift)
