import frappe
from frappe.tests import IntegrationTestCase

from shifa.setup.clinical_documents import CONSENT_PRINT_FORMAT, CONSENT_TEMPLATES, setup_clinical_documents
from shifa.setup.outpatient import APPOINTMENT_TYPES, setup_outpatient
from shifa.shifa.doctype.patient_consent.patient_consent import refuse, revoke
from shifa.tests.test_accounts import company, make_patient, make_practitioner

# 1x1 transparent PNG, as the signature pad saves it
SIGNATURE = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="

GENERAL, SURGERY, BLOOD = CONSENT_TEMPLATES[0][0], CONSENT_TEMPLATES[2][0], CONSENT_TEMPLATES[4][0]


def make_encounter(patient, practitioner):
	setup_outpatient()
	return frappe.get_doc(
		{
			"doctype": "Patient Encounter",
			"patient": patient.name,
			"practitioner": practitioner.name,
			"appointment_type": APPOINTMENT_TYPES[0][0],
			"encounter_date": frappe.utils.nowdate(),
			"company": company(),
		}
	).insert(ignore_permissions=True)


def render(doc):
	"""The document's default print format, as the print view renders it (without the page around it)."""
	html = frappe.db.get_value("Print Format", frappe.get_meta(doc.doctype).default_print_format, "html")
	return frappe.render_template(html, {"doc": doc, "letter_head": None, "no_letterhead": 1})


class TestConsent(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_clinical_documents()
		cls.practitioner = make_practitioner()

	def consent(self, template, **values):
		return frappe.get_doc(
			{"doctype": "Patient Consent", "consent_template": template, "patient": make_patient().name, **values}
		).insert(ignore_permissions=True)

	def test_templates_are_seeded_in_arabic(self):
		self.assertEqual(frappe.db.count("Consent Template", {"name": ("in", [t[0] for t in CONSENT_TEMPLATES])}), 8)
		self.assertEqual(frappe.db.get_value("Consent Template", SURGERY, "consent_type"), "Surgery / Procedure")
		self.assertEqual(frappe.get_meta("Patient Consent").default_print_format, CONSENT_PRINT_FORMAT)

	def test_placeholders_are_filled_and_escaped(self):
		doc = self.consent(SURGERY, practitioner=self.practitioner.name, procedure="Appendectomy <b>x</b>")
		self.assertIn(doc.patient_name, doc.body)
		self.assertIn(self.practitioner.practitioner_name, doc.body)
		self.assertIn("Appendectomy &lt;b&gt;x&lt;/b&gt;", doc.body)
		self.assertNotIn("{", doc.body)
		self.assertEqual(doc.status, "To Sign")
		self.assertTrue(doc.requires_witness and doc.requires_doctor_signature)

	def test_signing_needs_every_signature_then_freezes_the_text(self):
		doc = self.consent(SURGERY, practitioner=self.practitioner.name, procedure="Appendectomy")
		doc.signer_name = doc.patient_name
		doc.signature = SIGNATURE
		self.assertRaises(frappe.ValidationError, doc.submit)
		doc.reload()
		doc.update({"signer_name": doc.patient_name, "signature": SIGNATURE, "witness_name": "Nurse W"})
		doc.witness_signature = SIGNATURE
		self.assertRaises(frappe.ValidationError, doc.submit)
		doc.reload()
		doc.update(
			{
				"signer_name": doc.patient_name,
				"signature": SIGNATURE,
				"witness_name": "Nurse W",
				"witness_signature": SIGNATURE,
				"doctor_signature": SIGNATURE,
			}
		)
		doc.submit()
		self.assertEqual(doc.status, "Signed")
		self.assertTrue(doc.signed_on)
		body = doc.body
		# the template changes later; the signed text does not
		frappe.db.set_value("Consent Template", SURGERY, "body", "<p>changed</p>")
		doc.reload()
		self.assertEqual(doc.body, body)
		html = render(doc)
		self.assertIn('dir="rtl"', html)
		self.assertIn(doc.patient_name, html)

	def test_guardian_must_give_relation_and_reason(self):
		doc = self.consent(GENERAL, signer_type="Guardian / Relative", signer_name="Father", signature=SIGNATURE)
		self.assertRaises(frappe.ValidationError, doc.submit)
		doc.reload()
		doc.update({"signer_relation": "Father", "guardian_reason": "Minor", "signature": SIGNATURE})
		doc.submit()
		self.assertEqual(doc.status, "Signed")

	def test_refusal_and_revocation_keep_their_reason(self):
		refused = self.consent(BLOOD)
		self.assertRaises(frappe.ValidationError, refuse, refused.name, " ")
		refuse(refused.name, "Religious reasons")
		refused.reload()
		self.assertEqual((refused.status, refused.docstatus, refused.refusal_reason), ("Refused", 1, "Religious reasons"))

		signed = self.consent(GENERAL, signer_name="Patient", signature=SIGNATURE)
		self.assertRaises(frappe.ValidationError, revoke, signed.name, "Changed mind")  # not signed yet
		signed.submit()
		self.assertRaises(frappe.ValidationError, revoke, signed.name, "")
		revoke(signed.name, "Changed mind")
		signed.reload()
		self.assertEqual((signed.status, signed.revocation_reason), ("Revoked", "Changed mind"))
		self.assertTrue(signed.revoked_on)

	def test_filled_from_the_encounter_of_the_same_patient_only(self):
		patient = make_patient()
		encounter = make_encounter(patient, self.practitioner)
		doc = frappe.get_doc(
			{"doctype": "Patient Consent", "consent_template": GENERAL, "patient_encounter": encounter.name}
		).insert(ignore_permissions=True)
		self.assertEqual((doc.patient, doc.practitioner), (patient.name, self.practitioner.name))
		with self.assertRaises(frappe.ValidationError):
			self.consent(GENERAL, patient_encounter=encounter.name)
