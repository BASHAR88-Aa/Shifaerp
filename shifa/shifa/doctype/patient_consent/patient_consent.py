"""A patient's consent: the template's text filled with the patient's details, signed on screen by
the patient (or a guardian), a witness and the doctor. Signing submits it, which freezes the text
and the signatures. A patient may refuse instead (with the reason), and a signed consent may later
be revoked (with the reason); both stay on file."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import escape_html, formatdate, now_datetime

from shifa.clinical_documents import fill_from_related, patient_age

GUARDIAN = "Guardian / Relative"

PLACEHOLDERS = ("patient", "age", "national_id", "file_number", "doctor", "procedure", "date", "hospital")


class PatientConsent(Document):
	def validate(self):
		fill_from_related(self)
		if self.clinical_procedure and not self.procedure:
			self.procedure = frappe.db.get_value("Clinical Procedure", self.clinical_procedure, "procedure_template")
		self.patient_age = patient_age(self.patient, self.consent_date)
		template = frappe.db.get_value(
			"Consent Template",
			self.consent_template,
			["consent_type", "requires_witness", "requires_doctor_signature", "disabled"],
			as_dict=True,
		)
		if self.is_new() and template and template.disabled:
			frappe.throw(_("Consent template {0} is disabled").format(self.consent_template))
		if template:
			self.consent_type = template.consent_type
			self.requires_witness = template.requires_witness
			self.requires_doctor_signature = template.requires_doctor_signature
		if self.docstatus == 0:
			if self.status != "Refused":
				self.status = "To Sign"
			self.body = self.render_body()

	def render_body(self):
		body = frappe.db.get_value("Consent Template", self.consent_template, "body") or ""
		for key, value in self.placeholder_values().items():
			body = body.replace(f"{{{key}}}", escape_html(value or ""))
		return body

	def placeholder_values(self):
		patient = (
			frappe.db.get_value("Patient", self.patient, ["shifa_national_id", "shifa_file_number"], as_dict=True)
			if self.patient
			else None
		) or frappe._dict()
		return {
			"patient": self.patient_name or self.patient,
			"age": self.patient_age,
			"national_id": patient.shifa_national_id,
			"file_number": patient.shifa_file_number,
			"doctor": self.practitioner_name or self.practitioner,
			"procedure": self.procedure,
			"date": formatdate(self.consent_date, "dd-MM-yyyy") if self.consent_date else "",
			"hospital": self.company,
		}

	def before_submit(self):
		if self.status == "Refused":
			if not (self.refusal_reason or "").strip():
				frappe.throw(_("Please write the reason of the refusal."))
		else:
			self.check_ready_to_sign()
			self.status = "Signed"
		self.signed_on = now_datetime()

	def check_ready_to_sign(self):
		if not self.signer_name or not self.signature:
			frappe.throw(_("The signer name and signature are required."))
		if self.signer_type == GUARDIAN and not (self.signer_relation and self.guardian_reason):
			frappe.throw(_("Enter the relation of the guardian and why the patient cannot sign."))
		if self.requires_witness and not (self.witness_name and self.witness_signature):
			frappe.throw(_("This consent requires a witness name and signature."))
		if self.requires_doctor_signature and not self.doctor_signature:
			frappe.throw(_("This consent requires the doctor signature."))


@frappe.whitelist()
def refuse(name: str, reason: str) -> None:
	"""The patient refused: kept on file with the reason, unsigned."""
	doc = frappe.get_doc("Patient Consent", name)
	doc.check_permission("submit")
	if doc.docstatus != 0:
		frappe.throw(_("Only a consent waiting for a signature can be refused."))
	if not (reason or "").strip():
		frappe.throw(_("Please write the reason of the refusal."))
	doc.status = "Refused"
	doc.refusal_reason = reason.strip()
	doc.submit()


@frappe.whitelist()
def revoke(name: str, reason: str) -> None:
	"""The patient withdrew a consent they signed. The signed text stays on file."""
	doc = frappe.get_doc("Patient Consent", name)
	doc.check_permission("submit")
	if doc.docstatus != 1 or doc.status != "Signed":
		frappe.throw(_("Only a signed consent can be revoked."))
	if not (reason or "").strip():
		frappe.throw(_("Please write the reason of the revocation."))
	doc.db_set({"status": "Revoked", "revocation_reason": reason.strip(), "revoked_on": now_datetime()})
	doc.add_comment("Info", _("Consent revoked: {0}").format(reason.strip()))
