"""A patient on regular haemodialysis: vascular access, dry weight, viral status (which decides the
machines they may use), the weekly schedule and the usual dialysis prescription."""

import frappe
from frappe import _
from frappe.model.document import Document

from shifa.specialty.dialysis import isolation_of


class DialysisPatient(Document):
	def validate(self):
		self.isolation = isolation_of(self.hbv_status, self.hcv_status, self.hiv_status)
		seen = set()
		for slot in self.schedule:
			if slot.weekday in seen:
				frappe.throw(_("{0} is twice in the weekly schedule.").format(_(slot.weekday)))
			seen.add(slot.weekday)
			if slot.machine:
				machine_status = frappe.db.get_value("Dialysis Machine", slot.machine, "isolation")
				if machine_status != self.isolation:
					frappe.throw(
						_("Infection control: {0} ({1}) cannot be dialysed on {2}, which is reserved for {3} patients.").format(
							self.patient_name or self.patient, _(self.isolation), slot.machine, _(machine_status)
						),
						title=_("Wrong Dialysis Machine"),
					)
		last = frappe.get_all(
			"Dialysis Session",
			filters={"patient": self.patient, "status": "Completed", "ktv": (">", 0)},
			fields=["ktv"],
			order_by="session_date desc, start_time desc",
			limit=1,
		)
		self.last_ktv = last[0].ktv if last else 0
