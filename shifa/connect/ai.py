"""The AI assistant: Claude helps the doctor, who reviews everything it suggests.

- Patient Encounter: a case summary (key findings, red flags, next steps, what is missing) and a
  differential diagnosis with ICD-10 codes and reasoning, from which the doctor ticks the ones to
  add as the encounter's diagnoses.
- Inpatient Record: a draft discharge summary written into the discharge note for the doctor to
  edit.

Answers come in the user's language (Arabic by default). With "Anonymize Patient Data" on (the
default), the patient's name, phone numbers, national ID, address, file number and mother's name
are never sent: they are left out of the record, and removed from free text that quotes them, as
the Odoo suite does; any 12-digit number and any Iraqi mobile number are removed as well. Every call
is logged with its tokens (AI Usage Log) for cost control. The official `anthropic` SDK is used;
tests replace `call_api`."""

import json
import re

import frappe
from frappe import _
from frappe.utils import cint, getdate, now_datetime, strip_html

SETTINGS = "Shifa Settings"
DEFAULT_MODEL = "claude-opus-5-5"
# models that take the server-side refusal fallback
FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2"}
FALLBACK_BETA = "server-side-fallback-2026-07-01"
ALLOWED_ROLES = ("Physician", "Healthcare Administrator", "System Manager")
REDACTED = "[redacted]"

CASE_SUMMARY, DIFFERENTIAL, DISCHARGE = "Case Summary", "Differential Diagnosis", "Discharge Summary"

LANGUAGES = {"ar": "Arabic", "ckb": "Central Kurdish (Sorani, Arabic script)", "ku": "Kurdish (Sorani, Arabic script)", "en": "English", "tr": "Turkish", "fr": "French"}

SYSTEM_PROMPT = """You are a clinical documentation assistant inside a hospital information system in Iraq.
You help licensed doctors by summarising patient records and suggesting differential diagnoses.
Rules:
- Use only the clinical data provided. Do not invent findings, results or history.
- When data is missing, say what is missing instead of guessing.
- Be concise and clinically precise; use standard medical terminology.
- ICD-10 codes must be valid WHO ICD-10 codes (not ICD-10-CM extensions) and match the stated condition.
- Your output supports the doctor's judgement; never present it as a final diagnosis or prescription.
- Write every free-text field in this language: {language}."""

SUMMARY_SCHEMA = {
	"type": "object",
	"properties": {
		"summary": {"type": "string"},
		"key_findings": {"type": "array", "items": {"type": "string"}},
		"red_flags": {"type": "array", "items": {"type": "string"}},
		"next_steps": {"type": "array", "items": {"type": "string"}},
		"missing_information": {"type": "array", "items": {"type": "string"}},
	},
	"required": ["summary", "key_findings", "red_flags", "next_steps", "missing_information"],
	"additionalProperties": False,
}

DIAGNOSIS_SCHEMA = {
	"type": "object",
	"properties": {
		"diagnoses": {
			"type": "array",
			"items": {
				"type": "object",
				"properties": {
					"icd10_code": {"type": "string"},
					"name": {"type": "string"},
					"likelihood": {"type": "string", "enum": ["high", "medium", "low"]},
					"reasoning": {"type": "string"},
				},
				"required": ["icd10_code", "name", "likelihood", "reasoning"],
				"additionalProperties": False,
			},
		},
		"missing_information": {"type": "array", "items": {"type": "string"}},
	},
	"required": ["diagnoses", "missing_information"],
	"additionalProperties": False,
}

ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
# 12-digit unified national card numbers, and Iraqi mobiles: 07XX XXX XXXX, +964 7XX…, 00964 7XX…
NATIONAL_ID = re.compile(r"(?<!\d)\d{12}(?!\d)")
IRAQI_MOBILE = re.compile(r"(?<!\d)(?:\+?964|00964|0)[\s\-]*7\d{2}(?:[\s\-]*\d){7}(?!\d)")


class AIError(frappe.ValidationError):
	pass


def settings():
	return frappe.get_cached_doc(SETTINGS)


def check_allowed():
	if not cint(settings().get("ai_enabled")):
		frappe.throw(_("The AI assistant is not enabled. Enable it in Shifa Settings > External Connections."), AIError)
	if not set(ALLOWED_ROLES) & set(frappe.get_roles()):
		frappe.throw(_("Only doctors may use the AI assistant."), frappe.PermissionError)


# ---------------------------------------------------------------------------------------------
# Anonymization
# ---------------------------------------------------------------------------------------------


NAME_FIELDS = ("patient_name", "first_name", "middle_name", "last_name", "shifa_mother_name")
ID_FIELDS = (
	"name", "mobile", "phone", "email", "shifa_national_id", "shifa_file_number", "shifa_district",
	"shifa_member_id", "shifa_dhamani_beneficiary", "shifa_dhamani_card",
)


def patient_identifiers(patient):
	"""(identifiers removed as whole values, names removed word by word) of a patient: the names of
	the patient, the mother and the relatives; the numbers, file number, district and addresses."""
	p = frappe.db.get_value("Patient", patient, NAME_FIELDS + ID_FIELDS, as_dict=True) or frappe._dict()
	names = [p.get(f) for f in NAME_FIELDS]
	values = [p.get(f) for f in ID_FIELDS]
	for address in frappe.get_all(
		"Dynamic Link", filters={"link_doctype": "Patient", "link_name": patient, "parenttype": "Address"}, pluck="parent"
	):
		for line in frappe.db.get_value("Address", address, ["address_line1", "address_line2", "city"]) or ():
			values += [part for part in re.split(r"[,،]", line or "")]
	for relation in frappe.get_all("Patient Relation", filters={"parent": patient, "parenttype": "Patient"}, pluck="patient"):
		names.append(frappe.db.get_value("Patient", relation, "patient_name"))
	clean = lambda items: [str(v).strip() for v in items if v and str(v).strip()]
	return clean(values), clean(names)


def scrub(text, values, names=()):
	"""Free text without the patient's identifiers: each value whole, each name word by word (with
	an Arabic joined prefix: و ب ل ف ك ال), phone numbers however they are written, then any 12-digit
	national ID or Iraqi mobile number, in Latin or Arabic digits."""
	if not text:
		return text
	text = str(text).translate(ARABIC_DIGITS)
	tokens = set()
	for value in values:
		value = str(value).translate(ARABIC_DIGITS).strip()
		digits = re.sub(r"\D", "", value)
		if len(digits) >= 7 and len(digits) >= len(re.sub(r"[\s+\-()]", "", value)) - 1:
			# a phone written with spaces or dashes, or without its leading 0 / +964
			core = re.sub(r"^(?:00964|964|0)", "", digits) or digits
			text = re.sub(r"(?<!\d)(?:\+?964|00964|0)?[\s\-]*" + r"[\s\-]*".join(core) + r"(?!\d)", REDACTED, text)
		if len(value) >= 3:
			tokens.add(value)
	for name in names:
		name = str(name).strip()
		if len(name) >= 3:
			tokens.add(name)
		tokens.update(part for part in re.split(r"\s+", name) if len(part) >= 3)
	for token in sorted(tokens, key=len, reverse=True):
		text = re.sub(
			r"(?<!\w)(?:و|ب|ل|ف|ك|ال|وال|بال|لل)?" + re.escape(token) + r"(?!\w)", REDACTED, text, flags=re.IGNORECASE
		)
	text = NATIONAL_ID.sub(REDACTED, text)
	return IRAQI_MOBILE.sub(REDACTED, text)


# ---------------------------------------------------------------------------------------------
# The record as text
# ---------------------------------------------------------------------------------------------


def text_of(value):
	return strip_html(str(value or "")).strip()


def age_of(dob):
	if not dob:
		return "unknown"
	days = (getdate() - getdate(dob)).days
	return f"{days // 365} years" if days >= 730 else f"{days // 30} months"


def patient_context(patient, anonymize=True):
	p = frappe.get_doc("Patient", patient)
	lines = [] if anonymize else [f"Name: {p.patient_name}"]
	lines += [
		f"Age: {age_of(p.dob)}",
		f"Sex: {p.sex or 'unknown'}",
		f"Blood group: {p.blood_group or 'unknown'}",
		f"Allergies: {text_of(p.allergies) or 'none recorded'}",
		f"Current medication: {text_of(p.medication) or 'none recorded'}",
	]
	for label, field in (
		("Medical history", "medical_history"),
		("Surgical history", "surgical_history"),
		("Tobacco (current)", "tobacco_current_use"),
		("Other risk factors", "other_risk_factors"),
	):
		value = text_of(p.get(field))
		if value:
			lines.append(f"{label}: {value}")
	return "\n".join(lines)


def vitals_text(patient, encounter=None, inpatient_record=None, limit=1):
	filters = {"patient": patient, "docstatus": ("<", 2)}
	if encounter:
		filters["encounter"] = encounter
	if inpatient_record:
		filters["inpatient_record"] = inpatient_record
	rows = frappe.get_all(
		"Vital Signs",
		filters=filters,
		fields=["signs_date", "temperature", "pulse", "respiratory_rate", "bp", "bp_systolic", "bp_diastolic", "weight", "height", "bmi", "vital_signs_note"],
		order_by="signs_date desc, signs_time desc",
		limit=limit,
	)
	if not rows and encounter:
		return vitals_text(patient, limit=limit)
	out = []
	for v in rows:
		parts = []
		for label, value in (
			("Temp °C", v.temperature),
			("Pulse", v.pulse),
			("RR", v.respiratory_rate),
			("BP", v.bp or (f"{v.bp_systolic}/{v.bp_diastolic}" if v.bp_systolic else None)),
			("Weight kg", v.weight),
			("Height cm", v.height),
			("BMI", v.bmi),
		):
			if value:
				parts.append(f"{label} {value}")
		if v.vital_signs_note:
			parts.append(text_of(v.vital_signs_note))
		if parts:
			out.append(f"- {v.signs_date}: " + ", ".join(parts))
	return "\n".join(out)


def labs_text(patient, inpatient_record=None, limit=10):
	filters = {"patient": patient, "docstatus": ("<", 2)}
	if inpatient_record:
		filters["inpatient_record"] = inpatient_record
	lines = []
	for test in frappe.get_all("Lab Test", filters=filters, fields=["name", "lab_test_name", "result_date", "creation"], order_by="creation desc", limit=limit):
		rows = frappe.get_all(
			"Normal Test Result",
			filters={"parent": test.name, "parenttype": "Lab Test", "result_value": ("is", "set")},
			fields=["lab_test_name", "lab_test_event", "result_value", "lab_test_uom", "normal_range"],
			order_by="idx",
		)
		if not rows:
			continue
		results = "; ".join(
			f"{r.lab_test_event or r.lab_test_name} {r.result_value} {r.lab_test_uom or ''}".strip()
			+ (f" (normal {r.normal_range})" if r.normal_range else "")
			for r in rows
		)
		lines.append(f"- {getdate(test.result_date or test.creation)} {test.lab_test_name}: {results}")
	return "\n".join(reversed(lines))


def imaging_text(patient, limit=5):
	lines = []
	for obs in frappe.get_all(
		"Observation",
		filters={"patient": patient, "observation_category": "Imaging", "docstatus": ("<", 2), "result": ("is", "set")},
		fields=["observation_template", "result", "result_interpretation", "creation"],
		order_by="creation desc",
		limit=limit,
	):
		lines.append(f"- {getdate(obs.creation)} {obs.observation_template}: {text_of(obs.result_interpretation) or text_of(obs.result)}")
	return "\n".join(reversed(lines))


def diagnoses_of(doc):
	return ", ".join(row.diagnosis for row in doc.get("diagnosis") or []) or "none"


def encounter_text(encounter, anonymize=True):
	e = encounter
	parts = [
		"PATIENT",
		patient_context(e.patient, anonymize),
		"\nCURRENT VISIT",
		f"Date: {e.encounter_date}",
		f"Department: {e.medical_department or ''}",
		f"Visit type: {e.appointment_type or ''}",
		f"Complaints: {', '.join(r.complaint for r in e.get('symptoms') or []) or 'not recorded'}",
		f"Vital signs: {vitals_text(e.patient, encounter=e.name) or 'not recorded'}",
		f"Doctor's notes: {text_of(e.encounter_comment) or 'not recorded'}",
		f"Diagnoses already recorded: {diagnoses_of(e)}",
	]
	drugs = [
		f"{r.drug_name or r.drug_code or r.get('medication') or ''} {r.dosage or ''} {r.period or ''}".strip()
		for r in e.get("drug_prescription") or []
	]
	if drugs:
		parts.append("Prescribed now: " + "; ".join(drugs))
	tests = [r.lab_test_code or r.get("observation_template") or "" for r in e.get("lab_test_prescription") or []]
	tests += [r.get("observation_template") or "" for r in e.get("shifa_imaging_prescription") or []]
	if any(tests):
		parts.append("Ordered now: " + ", ".join(t for t in tests if t))
	labs = labs_text(e.patient)
	if labs:
		parts += ["\nLAB RESULTS (most recent)", labs]
	imaging = imaging_text(e.patient)
	if imaging:
		parts += ["\nIMAGING REPORTS", imaging]
	previous = frappe.get_all(
		"Patient Encounter",
		filters={"patient": e.patient, "docstatus": 1, "name": ("!=", e.name or "")},
		fields=["name", "encounter_date"],
		order_by="encounter_date desc",
		limit=5,
	)
	if previous:
		history = []
		for visit in reversed(previous):
			dx = frappe.get_all("Patient Encounter Diagnosis", filters={"parent": visit.name, "parenttype": "Patient Encounter"}, pluck="diagnosis")
			history.append(f"- {visit.encounter_date}: Dx {', '.join(dx) or '-'}")
		parts += ["\nPREVIOUS VISITS", "\n".join(history)]
	return "\n".join(parts)


def inpatient_text(record, anonymize=True):
	r = record
	parts = [
		"PATIENT",
		patient_context(r.patient, anonymize),
		"\nADMISSION",
		f"Admitted: {r.admitted_datetime or r.scheduled_date}",
		f"Discharge: {r.discharge_datetime or r.discharge_ordered_datetime or 'not yet'}",
		f"Department: {r.medical_department or ''}",
		f"Complaints on admission: {', '.join(c.complaint for c in r.get('chief_complaint') or []) or 'not recorded'}",
		f"Admission instructions: {text_of(r.admission_instruction) or 'none'}",
		f"Diagnoses: {diagnoses_of(r)}",
	]
	encounters = frappe.get_all(
		"Patient Encounter",
		filters={"inpatient_record": r.name, "docstatus": ("<", 2)},
		fields=["name", "encounter_date", "encounter_comment"],
		order_by="encounter_date asc",
		limit=20,
	)
	notes = [f"- {e.encounter_date}: {text_of(e.encounter_comment)}" for e in encounters if e.encounter_comment]
	if notes:
		parts += ["\nDOCTORS' NOTES", "\n".join(notes)]
	drugs = frappe.get_all(
		"Drug Prescription",
		filters={"parenttype": "Patient Encounter", "parent": ("in", [e.name for e in encounters] or [""])},
		fields=["drug_name", "drug_code", "dosage", "period"],
	)
	if drugs:
		parts += ["\nMEDICATIONS", "\n".join(f"- {d.drug_name or d.drug_code} {d.dosage or ''} {d.period or ''}".strip() for d in drugs)]
	labs = labs_text(r.patient, inpatient_record=r.name, limit=20)
	if labs:
		parts += ["\nLAB RESULTS", labs]
	vitals = vitals_text(r.patient, inpatient_record=r.name, limit=10)
	if vitals:
		parts += ["\nNURSING OBSERVATIONS", vitals]
	imaging = imaging_text(r.patient)
	if imaging:
		parts += ["\nIMAGING REPORTS", imaging]
	return "\n".join(parts)


# ---------------------------------------------------------------------------------------------
# Calling Claude
# ---------------------------------------------------------------------------------------------


def language_name():
	lang = frappe.db.get_value("User", frappe.session.user, "language") or frappe.local.lang or "ar"
	return LANGUAGES.get(lang.split("-")[0].split("_")[0], "Arabic")


def call_api(system, prompt, schema):
	"""One Messages API call with a JSON schema for the answer. Returns (data, usage). Kept apart so
	tests replace it."""
	try:
		import anthropic
	except ImportError:
		frappe.throw(_('The Python package "anthropic" is not installed on the server.'), AIError)
	s = settings()
	key = s.get_password("anthropic_api_key", raise_exception=False)
	client = anthropic.Anthropic(api_key=key, timeout=180) if key else anthropic.Anthropic(timeout=180)
	model = s.get("ai_model") or DEFAULT_MODEL
	params = {
		"model": model,
		"max_tokens": cint(s.get("ai_max_tokens")) or 16000,
		"system": system,
		"messages": [{"role": "user", "content": prompt}],
		"output_config": {"effort": s.get("ai_effort") or "medium", "format": {"type": "json_schema", "schema": schema}},
	}
	try:
		if model in FALLBACK_MODELS:
			response = client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **params)
		else:
			response = client.messages.create(**params)
	except anthropic.AuthenticationError:
		frappe.throw(_("The Anthropic API key is invalid. Check it in Shifa Settings."), AIError)
	except anthropic.PermissionDeniedError:
		frappe.throw(_("The Anthropic API key may not use the model {0}.").format(model), AIError)
	except anthropic.RateLimitError:
		frappe.throw(_("The AI service is busy (rate limit). Try again in a minute."), AIError)
	except anthropic.APIStatusError as e:
		frappe.throw(_("The AI service answered with an error ({0}): {1}").format(e.status_code, e.message), AIError)
	except anthropic.APIConnectionError:
		frappe.throw(_("The AI service cannot be reached. Check the server's internet connection."), AIError)
	usage = {
		"input_tokens": response.usage.input_tokens,
		"output_tokens": response.usage.output_tokens,
		"model": response.model,
		"request_id": getattr(response, "_request_id", None) or response.id,
	}
	if response.stop_reason == "refusal":
		frappe.throw(_("The AI service declined this request."), AIError)
	if response.stop_reason == "max_tokens":
		frappe.throw(_("The AI answer was too long and was cut. Raise the maximum answer length in Shifa Settings."), AIError)
	text = next((block.text for block in response.content if block.type == "text"), "")
	return json.loads(text), usage


def log(feature, doc, status, usage=None, error=None):
	usage = usage or {}
	return frappe.get_doc(
		{
			"doctype": "AI Usage Log",
			"user": frappe.session.user,
			"feature": feature,
			"reference_doctype": doc.doctype,
			"reference_name": doc.name,
			"model": usage.get("model") or settings().get("ai_model") or DEFAULT_MODEL,
			"input_tokens": cint(usage.get("input_tokens")),
			"output_tokens": cint(usage.get("output_tokens")),
			"request_id": usage.get("request_id"),
			"call_status": status,
			"error": (str(error) or "")[:500] if error else None,
		}
	).insert(ignore_permissions=True)


def run(feature, doc, prompt, schema):
	check_allowed()
	anonymize = cint(settings().get("ai_anonymize"))
	if anonymize and doc.get("patient"):
		prompt = scrub(prompt, *patient_identifiers(doc.patient))
	system = SYSTEM_PROMPT.format(language=language_name())
	try:
		data, usage = call_api(system, prompt, schema)
	except Exception as e:
		# The error undoes the request, so the failed call is committed first for the cost log (the
		# actions change nothing before they call).
		message = frappe.utils.strip_html(str(e)) or e.__class__.__name__
		log(feature, doc, "Failed", error=message)
		if not frappe.flags.in_test:
			frappe.db.commit()
		if isinstance(e, frappe.ValidationError):
			raise
		frappe.log_error(title="Shifa AI assistant")
		frappe.throw(_("The AI assistant failed: {0}").format(message), AIError)
	log(feature, doc, "Success", usage)
	return data


def review_note():
	return _("Generated by the AI assistant on {0}. Review before use; it does not replace clinical judgement.").format(
		frappe.format(now_datetime(), "Datetime")
	)


def summary_html(data):
	esc = frappe.utils.escape_html

	def section(title, items, css=""):
		if not items:
			return ""
		rows = "".join(f"<li>{esc(str(item))}</li>" for item in items)
		return f'<p class="{css}"><strong>{esc(title)}</strong></p><ul>{rows}</ul>'

	return (
		f"<p>{esc(str(data.get('summary') or ''))}</p>"
		+ section(_("Key findings"), data.get("key_findings"))
		+ section(_("Red flags"), data.get("red_flags"), "text-danger")
		+ section(_("Suggested next steps"), data.get("next_steps"))
		+ section(_("Missing information"), data.get("missing_information"), "text-muted")
		+ f'<p class="text-muted small"><em>{esc(review_note())}</em></p>'
	)


# ---------------------------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def case_summary(encounter: str) -> str:
	doc = frappe.get_doc("Patient Encounter", encounter)
	doc.check_permission("read")
	prompt = "Summarise this outpatient case for the treating doctor.\n\n" + encounter_text(doc, cint(settings().get("ai_anonymize")))
	html = summary_html(run(CASE_SUMMARY, doc, prompt, SUMMARY_SCHEMA))
	doc.db_set("shifa_ai_summary", html)
	return html


def find_diagnosis(code, name=None):
	"""A Diagnosis of Shifa's list with this ICD-10 code: "… (J18.9)", else the 3-character category."""
	if not code:
		return None
	for candidate in (code, code.split(".")[0]):
		found = frappe.db.get_value("Diagnosis", {"diagnosis": ("like", f"%({candidate})")}, "name")
		if found:
			return found
	return None


@frappe.whitelist(methods=["POST"])
def suggest_diagnoses(encounter: str) -> dict:
	doc = frappe.get_doc("Patient Encounter", encounter)
	doc.check_permission("read")
	text = encounter_text(doc, cint(settings().get("ai_anonymize")))
	if not (doc.get("symptoms") or text_of(doc.encounter_comment)):
		frappe.throw(_("Record the complaints or the doctor's notes first."))
	prompt = (
		"Suggest the most likely differential diagnoses (at most 6, most likely first) for this case, "
		"each with a WHO ICD-10 code and a short reasoning based on the data.\n\n" + text
	)
	data = run(DIFFERENTIAL, doc, prompt, DIAGNOSIS_SCHEMA)
	suggestions = []
	for item in (data.get("diagnoses") or [])[:6]:
		code = (item.get("icd10_code") or "").strip().upper()
		suggestions.append(
			{
				"code": code,
				"name": item.get("name"),
				"likelihood": item.get("likelihood") if item.get("likelihood") in ("high", "medium", "low") else "low",
				"reasoning": item.get("reasoning"),
				"diagnosis": find_diagnosis(code),
			}
		)
	return {"suggestions": suggestions, "missing_information": data.get("missing_information") or [], "note": review_note()}


@frappe.whitelist(methods=["POST"])
def add_diagnoses(encounter: str, picks: str | list) -> list:
	"""The suggestions the doctor ticked become the encounter's diagnoses. A code not yet in the
	diagnosis list is added to it as "name (CODE)"."""
	from shifa.connect.dhamani import ICD_CODE

	check_allowed()
	doc = frappe.get_doc("Patient Encounter", encounter)
	doc.check_permission("write")
	if doc.docstatus != 0:
		frappe.throw(_("Diagnoses can be added to a draft encounter only."))
	picks = json.loads(picks) if isinstance(picks, str) else picks
	if not picks:
		frappe.throw(_("Select at least one diagnosis."))
	have = {row.diagnosis for row in doc.get("diagnosis") or []}
	added = []
	for pick in picks:
		code = (pick.get("code") or "").strip().upper()
		name = (pick.get("name") or "").strip()
		diagnosis = pick.get("diagnosis") if pick.get("diagnosis") and frappe.db.exists("Diagnosis", pick.get("diagnosis")) else find_diagnosis(code)
		if not diagnosis:
			if not ICD_CODE.match(code) or not name:
				continue
			diagnosis = frappe.get_doc({"doctype": "Diagnosis", "diagnosis": f"{name[:120]} ({code})"}).insert(ignore_permissions=True).name
		if diagnosis not in have:
			doc.append("diagnosis", {"diagnosis": diagnosis})
			have.add(diagnosis)
			added.append(diagnosis)
	if not added:
		frappe.throw(_("None of the selected diagnoses could be added."))
	doc.save()
	doc.add_comment("Comment", _("Diagnoses added from AI suggestions, reviewed by {0}: {1}").format(frappe.session.user, ", ".join(added)))
	return added


@frappe.whitelist(methods=["POST"])
def discharge_summary(inpatient_record: str, replace: int = 0) -> str:
	doc = frappe.get_doc("Inpatient Record", inpatient_record)
	doc.check_permission("write")
	if text_of(doc.discharge_note) and not cint(replace):
		frappe.throw(_("The discharge note is not empty. Clear it first, or choose to replace it."))
	prompt = (
		"Write a draft discharge summary (course in hospital, key results, condition at discharge, "
		'follow-up). Put the narrative in "summary".\n\n' + inpatient_text(doc, cint(settings().get("ai_anonymize")))
	)
	html = summary_html(run(DISCHARGE, doc, prompt, SUMMARY_SCHEMA))
	doc.db_set("discharge_note", html)
	return html
