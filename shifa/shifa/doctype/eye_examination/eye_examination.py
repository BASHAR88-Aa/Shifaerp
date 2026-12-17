"""An eye examination (OD = right eye, OS = left eye). A pressure above 21 mmHg in either eye marks
the examination "High IOP" and leaves a note for a glaucoma work-up."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from shifa.specialty.ophthalmology import IOP_LIMIT, IOP_MAX, history, is_high_iop


class EyeExamination(Document):
	def onload(self):
		if self.patient:
			self.set_onload("history", history(self.patient, exclude=self.name))

	def validate(self):
		if not self.company:
			self.company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value(
				"Global Defaults", "default_company"
			)
		if self.patient and not self.patient_age:
			self.patient_age = frappe.get_doc("Patient", self.patient).get_age()
		for field in ("axis_od", "axis_os", "auto_axis_od", "auto_axis_os"):
			if not 0 <= (self.get(field) or 0) <= 180:
				frappe.throw(_("The cylinder axis must be between 0 and 180 degrees."))
		for field in ("cup_disc_od", "cup_disc_os"):
			if not 0 <= flt(self.get(field)) <= 1:
				frappe.throw(_("The cup/disc ratio must be between 0 and 1."))
		for field in ("iop_od", "iop_os"):
			if not 0 <= flt(self.get(field)) <= IOP_MAX:
				frappe.throw(_("The intraocular pressure must be between 0 and 80 mmHg."))
		if flt(self.pd) and not 40 <= flt(self.pd) <= 80:
			frappe.throw(_("The pupillary distance (PD) must be between 40 and 80 mm."))
		self.high_iop = 1 if is_high_iop(self.iop_od, self.iop_os) else 0

	def on_update(self):
		before = self.get_doc_before_save()
		if self.high_iop and not (before and before.high_iop):
			message = _(
				"High intraocular pressure: OD {0} / OS {1} mmHg (normal up to {2}). Consider glaucoma work-up."
			).format(flt(self.iop_od, 1), flt(self.iop_os, 1), IOP_LIMIT)
			self.add_comment("Comment", message)
			frappe.msgprint(message, title=_("High IOP"), indicator="orange", alert=True)
