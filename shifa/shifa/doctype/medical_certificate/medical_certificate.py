"""Medical documents the hospital issues: a medical report, sick leave, fitness certificate,
referral, birth or death notification. Issuing is submitting: an issued document cannot be changed,
only cancelled and amended. Each issued document gets a short verification code printed on it."""

import secrets

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import date_diff, getdate

from shifa.clinical_documents import fill_from_related, patient_age

# certificate type -> fields that must be filled before it is issued
REQUIRED = {
	"Sick Leave": ("leave_from", "leave_to"),
	"Referral": ("referred_to", "referral_reason"),
	"Birth Notification": ("birth_datetime", "baby_gender"),
	"Death Notification": ("death_datetime", "death_cause_immediate"),
}


class MedicalCertificate(Document):
	def validate(self):
		fill_from_related(self)
		self.patient_age = patient_age(self.patient, self.issue_date)
		if not self.diagnosis:
			self.diagnosis = diagnosis_of(self)
		self.leave_days = 0
		if self.leave_from and self.leave_to:
			if getdate(self.leave_to) < getdate(self.leave_from):
				frappe.throw(_("The sick leave must end after it starts."))
			self.leave_days = date_diff(self.leave_to, self.leave_from) + 1

	def before_submit(self):
		missing = [_(self.meta.get_label(f)) for f in REQUIRED.get(self.certificate_type, ()) if not self.get(f)]
		if missing:
			frappe.throw(_("Please fill in: {0}").format(", ".join(missing)))
		self.verification_code = secrets.token_hex(4).upper()
		self.issued_by = frappe.session.user


def diagnosis_of(doc):
	"""The diagnoses the doctor recorded on the encounter, or on the admission."""
	names = []
	if doc.patient_encounter:
		names = frappe.get_all(
			"Patient Encounter Diagnosis",
			filters={"parent": doc.patient_encounter, "parenttype": "Patient Encounter"},
			pluck="diagnosis",
			order_by="idx",
		)
	if not names and doc.inpatient_record:
		names = frappe.get_all(
			"Patient Encounter Diagnosis",
			filters={"parent": doc.inpatient_record, "parenttype": "Inpatient Record"},
			pluck="diagnosis",
			order_by="idx",
		)
	return "، ".join(n for n in names if n) or None
