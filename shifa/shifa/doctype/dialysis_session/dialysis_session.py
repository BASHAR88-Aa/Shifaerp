"""A haemodialysis session: machine (checked against the patient's isolation group and other
bookings), weights and ultrafiltration, blood pressure, the dialysis prescription, intradialytic
observations, complications, and adequacy (URR and Kt/V) from the pre and post urea."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, nowtime

from shifa.specialty.dialysis import (
	ACTIVE,
	HYPOTENSION_SBP,
	PRESCRIPTION,
	SHIFT_TIMES,
	adequacy,
	check_isolation,
	machine_busy,
	patient_isolation,
)


class DialysisSession(Document):
	def validate(self):
		if not self.company:
			self.company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value(
				"Global Defaults", "default_company"
			)
		self.fill_from_profile()
		if not self.start_time:
			self.start_time = SHIFT_TIMES[self.shift] if self.shift else nowtime()
		self.set_ultrafiltration()
		self.urr, self.ktv, adequate = adequacy(self.pre_urea, self.post_urea, self.duration, self.uf_achieved, self.post_weight)
		self.adequate = 1 if adequate else 0
		for row in self.observations:
			row.hypotension = 1 if row.systolic and row.systolic < HYPOTENSION_SBP else 0
		if self.machine:
			check_isolation(self.patient, self.machine)
			if self.status in ACTIVE:
				other = machine_busy(self.machine, self.session_date, self.start_time or "00:00:00", self.duration, self.name)
				if other:
					frappe.throw(_("{0} is already booked at this time ({1}).").format(self.machine, other))
		if self.invoiced and self.has_value_changed("status") and self.status != "Completed":
			frappe.throw(_("This session is already billed."))

	def fill_from_profile(self):
		profile = frappe.db.get_value(
			"Dialysis Patient", self.patient, ["vascular_access", "dry_weight", "practitioner", *PRESCRIPTION], as_dict=True
		)
		self.isolation = patient_isolation(self.patient)
		if not profile:
			return
		self.vascular_access = profile.vascular_access
		self.dry_weight = profile.dry_weight
		self.practitioner = self.practitioner or profile.practitioner
		if self.is_new():
			# the profile's prescription, where the session still has the empty or default value
			meta = self.meta
			for field in PRESCRIPTION:
				default = meta.get_field(field).default
				if profile.get(field) and (not self.get(field) or str(self.get(field)) in (default, f"{default}.0")):
					self.set(field, profile.get(field))

	def set_ultrafiltration(self):
		"""The UF goal is the weight above the dry weight, unless the nurse wrote another one."""
		before = self.get_doc_before_save()
		computed = max(flt(self.pre_weight) - flt(self.dry_weight), 0) if flt(self.pre_weight) and flt(self.dry_weight) else 0
		old_computed = (
			max(flt(before.pre_weight) - flt(before.dry_weight), 0) if before and flt(before.pre_weight) and flt(before.dry_weight) else 0
		)
		if not flt(self.uf_goal) or (before and flt(before.uf_goal) == flt(old_computed)):
			self.uf_goal = computed
		self.uf_achieved = (
			flt(self.pre_weight) - flt(self.post_weight) if flt(self.pre_weight) and flt(self.post_weight) else 0
		)

	def on_update(self):
		if self.status == "Completed" and frappe.db.exists("Dialysis Patient", self.patient):
			frappe.get_doc("Dialysis Patient", self.patient).save(ignore_permissions=True)

	@frappe.whitelist()
	def start(self):
		self.check_permission("write")
		if self.status != "Scheduled":
			frappe.throw(_("Only a scheduled session can be started."))
		if not self.machine:
			frappe.throw(_("Please choose the machine."))
		if frappe.db.get_value("Dialysis Machine", self.machine, "status") == "Under Maintenance":
			frappe.throw(_("{0} is under maintenance.").format(self.machine))
		if not flt(self.pre_weight):
			frappe.throw(_("Please record the pre-dialysis weight."))
		self.status = "On Dialysis"
		self.start_time = nowtime()
		self.nurse = self.nurse or frappe.session.user
		self.save()

	@frappe.whitelist()
	def complete(self):
		self.check_permission("write")
		if self.status != "On Dialysis":
			frappe.throw(_("Only a session on dialysis can be completed."))
		if not flt(self.post_weight):
			frappe.throw(_("Please record the post-dialysis weight of {0}.").format(self.patient_name))
		self.status = "Completed"
		self.save()

	@frappe.whitelist()
	def mark_missed(self):
		self.check_permission("write")
		if self.status != "Scheduled":
			frappe.throw(_("Only a scheduled session can be marked missed."))
		self.status = "Missed"
		self.save()

	@frappe.whitelist()
	def cancel_session(self):
		self.check_permission("write")
		if self.status == "Completed":
			frappe.throw(_("A completed session cannot be cancelled."))
		self.status = "Cancelled"
		self.save()
