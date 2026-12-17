"""A sterilization cycle: the sterilizer and program, temperature, pressure and exposure, the
indicators, and the sets loaded. Release checks the day's Bowie-Dick test (steam), that every set is
washed and packed and of the sterilizer's method, and the chemical indicator; the sets become
sterile until their shelf life runs out. A Bowie-Dick cycle records the sterilizer's daily test. A
biological indicator turning positive after release recalls the cycle's sets."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate, now_datetime, today

from shifa.support.cssd import BI_FAIL, BOWIE_DICK, DIRTY, PACKED, STEAM, STERILE, recall_cycle, sterile_until


class SterilizationCycle(Document):
	def validate(self):
		if self.program == BOWIE_DICK:
			self.set("sets", [])
			return
		method = self.sterilization_method or frappe.db.get_value("Sterilizer", self.sterilizer, "sterilization_method")
		wrong = [row.set_name or row.instrument_set for row in self.sets if frappe.db.get_value("Instrument Set", row.instrument_set, "sterilization_method") != method]
		if wrong:
			frappe.throw(_("These sets need another sterilization method: {0}").format(", ".join(wrong)), title=_("Wrong Sterilizer"))
		seen = set()
		for row in self.sets:
			if row.instrument_set in seen:
				frappe.throw(_("{0} is loaded twice.").format(row.set_name or row.instrument_set))
			seen.add(row.instrument_set)

	def on_update(self):
		if self.status == "Released for Use" and self.biological_indicator == BI_FAIL and self.has_value_changed("biological_indicator"):
			recall_cycle(self)

	@frappe.whitelist()
	def release(self):
		self.check_permission("write")
		if self.status != "Being Loaded":
			frappe.throw(_("Cycle {0} is already {1}.").format(self.name, _(self.status)))
		if self.program == BOWIE_DICK:
			if not self.bowie_dick_result:
				frappe.throw(_("Please record the Bowie-Dick result."))
			self.status = "Released for Use" if self.bowie_dick_result == "Passed" else "Failed"
			self.save()
			if self.bowie_dick_result == "Passed":
				frappe.db.set_value("Sterilizer", self.sterilizer, "last_bowie_dick", getdate(self.cycle_datetime))
			return self.status
		last_test = frappe.db.get_value("Sterilizer", self.sterilizer, "last_bowie_dick")
		if self.sterilization_method == STEAM and (not last_test or getdate(last_test) != getdate(today())):
			frappe.throw(_("Run and pass today's Bowie-Dick test on {0} first.").format(self.sterilizer), title=_("Bowie-Dick Test"))
		if not self.sets:
			frappe.throw(_("Add the sets loaded in the cycle."))
		not_packed = [row.set_name or row.instrument_set for row in self.sets if frappe.db.get_value("Instrument Set", row.instrument_set, "status") != PACKED]
		if not_packed:
			frappe.throw(_("These sets are not washed and packed: {0}").format(", ".join(not_packed)))
		if not self.chemical_indicator:
			frappe.throw(_("Please record the chemical indicator result."))
		if self.chemical_indicator == "Failed" or self.biological_indicator == BI_FAIL:
			self.status = "Failed"
			self.save()
			for row in self.sets:
				frappe.db.set_value("Instrument Set", row.instrument_set, "status", DIRTY)
			return self.status
		now = now_datetime()
		for row in self.sets:
			shelf_life = frappe.db.get_value("Instrument Set", row.instrument_set, "shelf_life_days")
			frappe.db.set_value(
				"Instrument Set",
				row.instrument_set,
				{"status": STERILE, "last_cycle": self.name, "sterilized_on": now, "sterile_until": sterile_until(shelf_life)},
			)
		self.status = "Released for Use"
		self.save()
		return self.status
