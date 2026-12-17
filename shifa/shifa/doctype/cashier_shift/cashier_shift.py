"""A cashier's shift: the cash in the drawer when it opens, every payment taken or paid back while
it is open, and the cash counted when it closes, in dinars and in dollars.

Each Payment Entry (receipt or refund) made by a user with an open shift is linked to it
(shifa.accounts.shifts). Expected cash = opening cash + cash received - cash paid out, counting
only the cash modes of payment (a card or transfer never reaches the drawer); the totals of every
mode, cash or not, are listed per currency for the closing report."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, now_datetime

from shifa.accounts.shifts import shift_payments

# What a closed shift keeps as it was counted.
CLOSED_FIGURES = ("opening_cash_iqd", "opening_cash_usd", "counted_cash_iqd", "counted_cash_usd")
COMPUTED = (
	"cashier",
	"opened_at",
	"closed_at",
	"received_iqd",
	"paid_out_iqd",
	"expected_cash_iqd",
	"difference_iqd",
	"received_usd",
	"paid_out_usd",
	"expected_cash_usd",
	"difference_usd",
	"payment_count",
)


class CashierShift(Document):
	def before_insert(self):
		# a cashier opens their own shift; a manager may open one for someone else
		if not self.cashier or not is_manager():
			self.cashier = frappe.session.user
		self.status = "Open"
		self.opened_at = now_datetime()

	def validate(self):
		self.set_currencies()
		if not self.company:
			self.company = frappe.defaults.get_user_default("Company") or frappe.db.get_value("Company", {}, "name")
		if flt(self.opening_cash_iqd) < 0 or flt(self.opening_cash_usd) < 0:
			frappe.throw(_("Opening cash cannot be negative"))
		self.refuse_changes_when_closed()
		if self.status == "Open":
			self.refuse_second_open_shift()
			self.set_totals()

	def set_currencies(self):
		settings = frappe.get_cached_doc("Shifa Settings")
		self.base_currency = self.base_currency or settings.base_currency or "IQD"
		self.foreign_currency = self.foreign_currency or settings.foreign_currency or "USD"

	def refuse_second_open_shift(self):
		other = frappe.db.get_value(
			"Cashier Shift", {"cashier": self.cashier, "status": "Open", "name": ("!=", self.name)}, "name"
		)
		if other:
			frappe.throw(
				_("{0} already has an open cashier shift: {1}").format(self.cashier_name or self.cashier, other),
				title=_("Shift Already Open"),
			)

	def refuse_changes_when_closed(self):
		"""A closed shift's figures stay as they were counted; only its notes can change."""
		before = self.get_doc_before_save()
		if not before or before.status != "Closed":
			return
		changed = self.status != "Closed" or any(
			flt(self.get(field)) != flt(before.get(field)) for field in CLOSED_FIGURES
		) or self.company != before.company
		if changed:
			frappe.throw(_("This cashier shift is closed: only its notes can be changed."))
		# what the screen sent for the computed fields is not taken either
		for field in COMPUTED:
			self.set(field, before.get(field))

	def set_totals(self):
		"""Totals per mode of payment and currency, and the expected cash in each currency."""
		groups = {}
		payments = shift_payments(self.name) if not self.is_new() else []
		for pe in payments:
			key = (pe.mode_of_payment or "", pe.currency)
			row = groups.setdefault(
				key,
				frappe._dict(mode_of_payment=pe.mode_of_payment, currency=pe.currency, is_cash=pe.is_cash, payments=0, received=0, paid_out=0),
			)
			row.payments += 1
			if pe.payment_type == "Receive":
				row.received += flt(pe.amount)
			else:
				row.paid_out += flt(pe.amount)
		self.set("totals", [])
		for key in sorted(groups, key=lambda k: (not groups[k].is_cash, k[1] != self.base_currency, k[0], k[1])):
			row = groups[key]
			row.net = row.received - row.paid_out
			self.append("totals", row)
		self.payment_count = len(payments)

		def cash(currency, field):
			return sum(flt(row.get(field)) for row in groups.values() if row.is_cash and row.currency == currency)

		self.received_iqd = cash(self.base_currency, "received")
		self.paid_out_iqd = cash(self.base_currency, "paid_out")
		self.received_usd = cash(self.foreign_currency, "received")
		self.paid_out_usd = cash(self.foreign_currency, "paid_out")
		self.expected_cash_iqd = flt(self.opening_cash_iqd) + self.received_iqd - self.paid_out_iqd
		self.expected_cash_usd = flt(self.opening_cash_usd) + self.received_usd - self.paid_out_usd
		self.difference_iqd = flt(self.counted_cash_iqd) - self.expected_cash_iqd
		self.difference_usd = flt(self.counted_cash_usd) - self.expected_cash_usd

	@frappe.whitelist()
	def close_shift(self, counted_cash_iqd=0, counted_cash_usd=0, notes=None):
		"""Count the drawer and close: the totals are frozen as they are now."""
		self.check_permission("write")
		if self.status != "Open":
			frappe.throw(_("Cashier shift {0} is already closed.").format(self.name))
		if not is_manager() and self.cashier != frappe.session.user:
			frappe.throw(_("Only the cashier of this shift or an accounts manager can close it."), frappe.PermissionError)
		if flt(counted_cash_iqd) < 0 or flt(counted_cash_usd) < 0:
			frappe.throw(_("Counted cash cannot be negative"))
		self.counted_cash_iqd = flt(counted_cash_iqd)
		self.counted_cash_usd = flt(counted_cash_usd)
		if notes:
			self.notes = notes
		self.set_currencies()
		self.set_totals()
		self.status = "Closed"
		self.closed_at = now_datetime()
		self.save()
		if flt(self.difference_iqd) or flt(self.difference_usd):
			self.add_comment(
				"Info",
				_("Shift closed with a cash difference of {0} / {1}.").format(
					frappe.format_value(self.difference_iqd, {"fieldtype": "Currency", "options": self.base_currency}),
					frappe.format_value(self.difference_usd, {"fieldtype": "Currency", "options": self.foreign_currency}),
				),
			)
		return self.name


def is_manager(user=None):
	roles = frappe.get_roles(user)
	return "Accounts Manager" in roles or "System Manager" in roles


def open_shift_of(user=None):
	"""The user's open shift, if any."""
	return frappe.db.get_value("Cashier Shift", {"cashier": user or frappe.session.user, "status": "Open"}, "name")


@frappe.whitelist()
def my_shift():
	"""The current user's open shift, for the "My Shift" button."""
	return open_shift_of()


@frappe.whitelist()
def open_my_shift(opening_cash_iqd=0, opening_cash_usd=0):
	"""Open a shift for the current user, or return the one already open."""
	frappe.has_permission("Cashier Shift", "create", throw=True)
	existing = open_shift_of()
	if existing:
		return existing
	shift = frappe.get_doc(
		{
			"doctype": "Cashier Shift",
			"cashier": frappe.session.user,
			"opening_cash_iqd": flt(opening_cash_iqd),
			"opening_cash_usd": flt(opening_cash_usd),
		}
	)
	shift.insert()
	return shift.name


def require_shift():
	return cint(frappe.db.get_single_value("Shifa Settings", "require_cashier_shift"))
