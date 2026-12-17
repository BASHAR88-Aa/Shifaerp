"""An instrument set and its way round the CSSD: received dirty, washed and packed, sterilized in a
cycle (sterile until the shelf life runs out), issued to a ward or theatre, returned dirty. Each
issue is kept with the cycle that sterilized the set, so a recall finds where it went."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, getdate, now_datetime, today

from shifa.support.cssd import DIRTY, EXPIRED, ISSUED, PACKED, RECALLED, STERILE


class InstrumentSet(Document):
	def validate(self):
		self.instrument_count = sum(cint(row.qty) for row in self.items)

	@frappe.whitelist()
	def pack(self):
		"""Washed, checked against the contents and packed, ready for a cycle."""
		self.check_permission("write")
		if self.status not in (DIRTY, EXPIRED, RECALLED):
			frappe.throw(_("{0} is not waiting for washing.").format(self.set_name))
		self.status = PACKED
		self.save()
		return self.status

	@frappe.whitelist()
	def issue(self, issued_to: str | None = None, issue_reference: str | None = None):
		self.check_permission("write")
		if self.status != STERILE:
			frappe.throw(_("{0} is not sterile and cannot be issued.").format(self.set_name), title=_("Not Sterile"))
		if self.sterile_until and getdate(self.sterile_until) < getdate(today()):
			self.db_set("status", EXPIRED)
			frappe.throw(
				_("The sterility of {0} has expired. Send it back for re-processing.").format(self.set_name), title=_("Sterility Expired")
			)
		self.update({"status": ISSUED, "issued_to": issued_to, "issue_reference": issue_reference, "use_count": cint(self.use_count) + 1})
		self.append(
			"issues",
			{
				"issued_on": now_datetime(),
				"sterilization_cycle": self.last_cycle,
				"issued_to": issued_to,
				"issue_reference": issue_reference,
			},
		)
		self.save()
		return self.status

	@frappe.whitelist()
	def return_set(self, complete: bool | int = 1, note: str | None = None):
		"""Back from the ward or theatre, dirty; an incomplete set is noted on its history."""
		self.check_permission("write")
		if self.status != ISSUED:
			frappe.throw(_("{0} is not issued.").format(self.set_name))
		open_issues = [row for row in self.issues if not row.returned_on]
		if open_issues:
			row = open_issues[-1]
			row.update({"returned_on": now_datetime(), "returned_complete": 1 if cint(complete) else 0, "note": note})
		if not cint(complete):
			self.add_comment("Comment", _("Set returned incomplete: {0}").format(note or ""))
		self.update({"status": DIRTY, "issued_to": None, "issue_reference": None})
		self.save()
		return self.status
