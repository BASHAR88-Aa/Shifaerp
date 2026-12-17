"""A blood request from a ward or the emergency room: the component and number of units, the
urgency, compatible units reserved by Select Units (the patient's own ABO/Rh group first, then the
other compatible groups, each by the earliest expiry), their crossmatch, Issue, and the transfusion
of each unit. An emergency request may be issued uncrossmatched."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, now_datetime

from shifa.support.blood_bank import (
	EMERGENCY,
	PENDING,
	compatible_units,
	is_compatible,
	signed_transfusion_consent,
)


class BloodRequest(Document):
	def validate(self):
		if not self.company:
			self.company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value(
				"Global Defaults", "default_company"
			)
		if cint(self.units) <= 0:
			frappe.throw(_("Request at least one unit."))
		if self.blood_group and self.patient and not frappe.db.get_value("Patient", self.patient, "blood_group"):
			frappe.db.set_value("Patient", self.patient, "blood_group", self.blood_group)
		before = {row.name: row.result for row in (self.get_doc_before_save() or frappe._dict(crossmatches=[])).crossmatches}
		for row in self.crossmatches:
			if row.result != before.get(row.name, PENDING) and row.result != PENDING:
				row.tested_by = frappe.session.user
				row.tested_on = now_datetime()
		self.set_crossmatched()

	def on_update(self):
		before = self.get_doc_before_save()
		if not before:
			return
		old = {row.name: row.result for row in before.crossmatches}
		for row in self.crossmatches:
			if (
				row.result == "Incompatible"
				and old.get(row.name) != "Incompatible"
				and frappe.db.get_value("Blood Unit", row.blood_unit, ["status", "blood_request"]) == ("Reserved", self.name)
			):
				self.free_unit(row.blood_unit)

	def set_crossmatched(self):
		lines = self.crossmatches
		if (
			self.status == "Requested"
			and lines
			and all(row.result != PENDING for row in lines)
			and any(row.result == "Compatible" for row in lines)
		):
			self.status = "Crossmatched"

	def free_unit(self, unit):
		frappe.db.set_value("Blood Unit", unit, {"status": "Available", "blood_request": None, "patient": None, "patient_name": None})

	def my_units(self, statuses):
		return frappe.get_all("Blood Unit", filters={"blood_request": self.name, "status": ("in", statuses)}, pluck="name")

	@frappe.whitelist()
	def send_request(self):
		self.check_permission("write")
		if not self.blood_group:
			frappe.throw(_("Please enter the blood group of {0}.").format(self.patient_name or self.patient))
		if self.status == "Draft":
			self.status = "Requested"
			self.save()
		return self.status

	@frappe.whitelist()
	def select_units(self):
		"""Reserve compatible available units, first expiry first, and add their crossmatch lines."""
		self.check_permission("write")
		if self.status in ("Issued Out", "Transfused", "Cancelled"):
			frappe.throw(_("Blood request {0} is already {1}.").format(self.name, _(self.status)))
		if self.status == "Draft":
			self.send_request()
		needed = cint(self.units) - len([row for row in self.crossmatches if row.result != "Incompatible"])
		if needed <= 0:
			return []
		used = {row.blood_unit for row in self.crossmatches}
		chosen = compatible_units(self.blood_group, self.component, self.company, exclude=used)[:needed]
		if not chosen:
			frappe.throw(
				_("No compatible {0} unit is available for {1}.").format(_(self.component), _(self.blood_group)),
				title=_("No Compatible Blood"),
			)
		for unit in chosen:
			frappe.db.set_value(
				"Blood Unit", unit.name, {"status": "Reserved", "blood_request": self.name, "patient": self.patient, "patient_name": self.patient_name}
			)
			self.append("crossmatches", {"blood_unit": unit.name})
		self.save()
		if len(chosen) < needed:
			frappe.msgprint(_("Only {0} of {1} units are available.").format(len(chosen), needed), indicator="orange", alert=True)
			self.add_comment("Comment", _("Only {0} of {1} units are available.").format(len(chosen), needed))
		return [unit.name for unit in chosen]

	@frappe.whitelist()
	def issue(self):
		"""Issue the crossmatched compatible units (all reserved units for an uncrossmatched emergency)."""
		self.check_permission("write")
		reserved = set(self.my_units(["Reserved"]))
		lines = [row for row in self.crossmatches if row.blood_unit in reserved]
		if self.urgency != EMERGENCY:
			if any(row.result == PENDING for row in lines):
				frappe.throw(_("Complete the crossmatch before issuing the units."), title=_("Crossmatch Pending"))
			lines = [row for row in lines if row.result == "Compatible"]
		if not lines:
			frappe.throw(_("There is no unit ready to issue for {0}.").format(self.name))
		for row in lines:
			group = frappe.db.get_value("Blood Unit", row.blood_unit, "blood_group")
			if not is_compatible(self.blood_group, group, self.component):
				frappe.throw(_("Unit {0} is not ABO/Rh compatible with the patient.").format(row.blood_unit), title=_("Incompatible Blood"))
		if not self.consent:
			self.consent = signed_transfusion_consent(self.patient)
		if not self.consent:
			frappe.msgprint(
				_("{0} has no signed blood transfusion consent.").format(self.patient_name or self.patient),
				title=_("Transfusion Consent"),
				indicator="orange",
			)
		issued_on = now_datetime()
		for row in lines:
			frappe.db.set_value("Blood Unit", row.blood_unit, {"status": "Issued Out", "issued_on": issued_on})
		self.status = "Issued Out"
		self.units_issued = len(self.my_units(["Issued Out", "Transfused"]))
		self.save()
		return [row.blood_unit for row in lines]

	def check_done(self):
		"""Transfused once no issued unit is left."""
		self.reload()
		self.units_issued = len(self.my_units(["Issued Out", "Transfused"]))
		if self.status == "Issued Out" and not self.my_units(["Issued Out"]):
			self.status = "Transfused"
		self.save(ignore_permissions=True)

	def release_unit_lines(self, units):
		self.reload()
		self.units_issued = len(self.my_units(["Issued Out", "Transfused"]))
		if self.status == "Issued Out" and not self.units_issued:
			self.status = "Crossmatched"
		self.save(ignore_permissions=True)

	@frappe.whitelist()
	def cancel_request(self):
		self.check_permission("write")
		if self.my_units(["Issued Out", "Transfused"]):
			frappe.throw(_("Units were already issued; return them to stock first."))
		for unit in self.my_units(["Reserved"]):
			self.free_unit(unit)
		self.status = "Cancelled"
		self.save()
		return self.status
