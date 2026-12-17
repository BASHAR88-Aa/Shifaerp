"""A delivery: the mode, the labour and the mother's blood loss (postpartum haemorrhage over 500 ml,
or 1000 ml after a caesarean), and the newborns. Submitting it marks the pregnancy delivered, counts
the birth in the obstetric history and opens a patient file for each live-born baby."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, get_datetime, getdate

from shifa.specialty.obstetrics import ONGOING, gestational_age, is_pph, newborn_flags, register_newborn


class DeliveryRecord(Document):
	def validate(self):
		pregnancy = frappe.db.get_value(
			"Pregnancy", self.pregnancy, ["patient", "lmp", "status", "company", "practitioner"], as_dict=True
		)
		self.patient = pregnancy.patient
		if not self.company:
			self.company = pregnancy.company
		if not self.practitioner:
			self.practitioner = pregnancy.practitioner
		if self.inpatient_record and frappe.db.get_value("Inpatient Record", self.inpatient_record, "patient") != self.patient:
			frappe.throw(_("The inpatient record is of another patient"))
		self.gestational_age = gestational_age(pregnancy.lmp, getdate(get_datetime(self.delivery_datetime)))
		self.pph = 1 if is_pph(self.mode, self.blood_loss_ml) else 0
		for baby in self.newborns:
			if not (0 <= cint(baby.apgar_1) <= 10 and 0 <= cint(baby.apgar_5) <= 10):
				frappe.throw(_("APGAR scores are between 0 and 10."))
			newborn_flags(baby)

	def before_submit(self):
		if not self.newborns:
			frappe.throw(_("Please record the newborn(s) first."))
		if frappe.db.get_value("Pregnancy", self.pregnancy, "status") != ONGOING:
			frappe.throw(_("The pregnancy {0} is not ongoing").format(self.pregnancy))

	def on_submit(self):
		alive = len([b for b in self.newborns if b.outcome == "Live Birth"])
		pregnancy = frappe.get_doc("Pregnancy", self.pregnancy)
		pregnancy.status = "Gave Birth"
		pregnancy.para = cint(pregnancy.para) + 1
		pregnancy.living_children = cint(pregnancy.living_children) + alive
		pregnancy.flags.ignore_permissions = True
		pregnancy.save()
		for baby in self.newborns:
			register_newborn(self, baby)

	def on_cancel(self):
		"""The pregnancy goes back to ongoing; the babies' files are kept (they may have visits)."""
		alive = len([b for b in self.newborns if b.outcome == "Live Birth"])
		pregnancy = frappe.get_doc("Pregnancy", self.pregnancy)
		if pregnancy.status == "Gave Birth":
			pregnancy.status = ONGOING
			pregnancy.para = max(cint(pregnancy.para) - 1, 0)
			pregnancy.living_children = max(cint(pregnancy.living_children) - alive, 0)
			pregnancy.flags.ignore_permissions = True
			pregnancy.save()
