"""Laboratory analyzers: results arrive from the lab bridge (shifa/tools/lab_bridge.py) and are
written into the Lab Tests of the sample, for the technician to check and submit.

The bridge posts every analyzer message, ASTM, HL7 or JSON, with the Lab Interface Token. The
message is kept (Lab Analyzer Message), parsed, and each sample id is looked up as Shifa's sample
number, the one on the sample label's barcode. Nothing else the analyzer sends (patient id, name)
is used to find the patient. Each result's analyzer code is mapped to the Lab Test Template and
result line set on the Lab Analyzer, converted to the hospital's unit and rounded. A message whose
sample is not found stays "Sample Not Found" to be corrected and processed again.

The analyzer can also ask which tests a barcode needs (host query): an ASTM Q record is answered
with an order of the analyzer's codes for the tests still waiting on that sample, and
/api/method/shifa.connect.lab_interface.orders answers the same in JSON."""

import json
from contextlib import contextmanager

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import getdate, now_datetime

from shifa.barcode import normalize
from shifa.connect import lab_protocols as protocols
from shifa.connect.api_auth import authorized, json_body, raw_body, respond

NEW, PROCESSED, PARTIAL, UNMATCHED, ERROR = "New", "Processed", "Partly Matched", "Sample Not Found", "Error"
RESULTS, QUERY = "Results", "Host Query"


@contextmanager
def as_system():
	"""The bridge has no login: once its token is checked, the work is done as the Administrator,
	the way Odoo's controller runs as the superuser."""
	user = frappe.session.user
	frappe.set_user("Administrator")
	try:
		yield
	finally:
		frappe.set_user(user)


# ---------------------------------------------------------------------------------------------
# Samples and their tests
# ---------------------------------------------------------------------------------------------


def find_sample(sample_id):
	"""The Sample Collection whose number is on the barcode, or None."""
	sample_id = normalize(sample_id).upper()
	if not sample_id:
		return None
	return frappe.db.get_value("Sample Collection", {"name": sample_id, "docstatus": ("<", 2)}, "name")


def open_lab_tests(sample):
	return frappe.get_all(
		"Lab Test", filters={"sample": sample, "docstatus": 0}, pluck="name", order_by="creation asc"
	)


def open_observations(sample):
	"""Observations waiting on a sample: Marley links them through the sample's rows (one per
	ordered Observation Template, with its service request)."""
	orders = frappe.get_all(
		"Observation Sample Collection", filters={"parenttype": "Sample Collection", "parent": sample}, pluck="service_request"
	)
	orders = [o for o in orders if o]
	if not orders:
		return []
	return frappe.get_all(
		"Observation",
		filters={"service_request": ("in", orders), "docstatus": 0, "has_component": 0},
		fields=["name", "observation_template"],
	)


def matching_row(lab_test, mapping):
	"""The result line of a Lab Test that a mapping fills: the line of the mapped template with the
	mapped result name, or the template's own line for a single test."""
	name = (mapping.result_name or "").strip().lower()
	template_name = (frappe.get_cached_value("Lab Test Template", mapping.lab_test_template, "lab_test_name") or "").lower()
	for row in lab_test.normal_test_items:
		if row.template != mapping.lab_test_template:
			continue
		names = {(row.lab_test_name or "").strip().lower(), (row.lab_test_event or "").strip().lower()}
		if name and name in names:
			return row
		if not name and template_name in names:
			return row
	return None


def import_results(analyzer, sample, results):
	"""Write the sample's results; returns (imported, unknown codes, lab tests touched)."""
	lab_tests = [frappe.get_doc("Lab Test", name) for name in open_lab_tests(sample)]
	observations = open_observations(sample)
	changed, touched, unknown, imported = set(), [], [], 0
	for result in results:
		code = (result.get("code") or "").strip()
		mapping = analyzer.mapping_for(code)
		if not mapping:
			unknown.append(code or "?")
			continue
		value = protocols.convert(str(result.get("value") or ""), mapping.conversion_factor or 1.0, mapping.decimals)
		comment = _("From {0}").format(analyzer.analyzer_name)
		flag = (result.get("flag") or "").strip()
		if flag and flag.upper() not in ("N", "F"):
			comment += f" ({flag})"
		done = False
		if mapping.lab_test_template:
			for lab_test in lab_tests:
				row = matching_row(lab_test, mapping)
				if row:
					row.result_value = value
					row.lab_test_comment = comment
					changed.add(lab_test.name)
					done = True
					break
		elif mapping.observation_template:
			for obs in observations:
				if obs.observation_template == mapping.observation_template:
					doc = frappe.get_doc("Observation", obs.name)
					doc.update({"result": value, "note": comment})
					doc.flags.ignore_permissions = True
					doc.save()
					touched.append(obs.name)
					done = True
					break
		if done:
			imported += 1
		else:
			unknown.append(code)
	for lab_test in lab_tests:
		if lab_test.name in changed:
			lab_test.flags.ignore_permissions = True
			lab_test.save()
			touched.append(lab_test.name)
	return imported, unknown, touched


# ---------------------------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------------------------


def payload_of(message, protocol):
	if protocol == protocols.JSON:
		return json.loads(message.raw_message or "{}")
	return message.raw_message or ""


def process(message):
	"""Parse a received message and import its samples. Safe to run again after a correction."""
	analyzer = frappe.get_doc("Lab Analyzer", message.analyzer)
	try:
		samples, queries = protocols.parse(analyzer.protocol, payload_of(message, analyzer.protocol))
	except (ValueError, TypeError, KeyError, AttributeError) as e:
		message.update({"message_status": ERROR, "log": str(e)})
		message.save(ignore_permissions=True)
		return message
	if queries and not samples:
		message.update(
			{"message_type": QUERY, "samples": ", ".join(queries), "message_status": PROCESSED, "log": ""}
		)
		message.save(ignore_permissions=True)
		return message

	log, touched, imported, missing_samples, unknown_codes = [], [], 0, 0, 0
	for sample in samples:
		sample_id = (sample.get("sample_id") or "").strip()
		name = find_sample(sample_id)
		if not name:
			missing_samples += 1
			log.append(_("Sample {0}: not found").format(sample_id or "?"))
			continue
		count, unknown, tests = import_results(analyzer, name, sample.get("results") or [])
		imported += count
		touched += [t for t in tests if t not in touched]
		if not tests and not count:
			log.append(_("Sample {0}: no test waiting for these results").format(sample_id))
		if unknown:
			unknown_codes += len(unknown)
			log.append(_("Sample {0}: codes not mapped or not ordered: {1}").format(sample_id, ", ".join(unknown)))
	if not touched:
		status = UNMATCHED
	elif missing_samples or unknown_codes:
		status = PARTIAL
	else:
		status = PROCESSED
	message.update(
		{
			"message_type": RESULTS,
			"samples": ", ".join(filter(None, (s.get("sample_id") for s in samples))),
			"lab_tests": ", ".join(touched),
			"result_count": imported,
			"message_status": status,
			"log": "\n".join(log),
		}
	)
	message.save(ignore_permissions=True)
	return message


def receive(analyzer, payload):
	"""Keep a message from an analyzer and process it."""
	raw = json.dumps(payload, ensure_ascii=False) if isinstance(payload, dict | list) else payload
	message = frappe.get_doc(
		{
			"doctype": "Lab Analyzer Message",
			"analyzer": analyzer.name,
			"received_at": now_datetime(),
			"raw_message": raw,
			"message_status": NEW,
		}
	).insert(ignore_permissions=True)
	return process(message)


@frappe.whitelist(methods=["POST"])
def reprocess(name: str) -> str:
	"""Lab Analyzer Message > Process Again, after the sample number or the mapping was corrected."""
	message = frappe.get_doc("Lab Analyzer Message", name)
	message.check_permission("write")
	return process(message).message_status


# ---------------------------------------------------------------------------------------------
# Host query
# ---------------------------------------------------------------------------------------------


def ordered_codes(analyzer, sample):
	"""The analyzer's codes for the tests still waiting on a sample."""
	templates = set(frappe.get_all("Lab Test", filters={"sample": sample, "docstatus": 0}, pluck="template"))
	observation_templates = {o.observation_template for o in open_observations(sample)}
	codes = []
	for row in analyzer.mappings:
		if (row.lab_test_template and row.lab_test_template in templates) or (
			row.observation_template and row.observation_template in observation_templates
		):
			if row.analyzer_code not in codes:
				codes.append(row.analyzer_code)
	return sorted(codes)


def order_for(analyzer, sample):
	s = frappe.db.get_value(
		"Sample Collection", sample, ["name", "patient", "patient_name", "patient_sex", "emergency_record"], as_dict=True
	)
	file_number, dob = frappe.db.get_value("Patient", s.patient, ["shifa_file_number", "dob"]) or (None, None)
	codes = ordered_codes(analyzer, sample)
	return {
		"sample_id": s.name,
		"patient_id": file_number or s.patient,
		"patient_name": s.patient_name,
		"birth_date": str(dob) if dob else None,
		"sex": {"Male": "M", "Female": "F"}.get(s.patient_sex, "U"),
		"priority": "STAT" if s.emergency_record else "ROUTINE",
		"tests": codes,
		"astm": protocols.build_astm_order(
			s.name, codes, file_number or s.patient, s.patient_name, getdate(dob) if dob else None, s.patient_sex, bool(s.emergency_record)
		),
	}


# ---------------------------------------------------------------------------------------------
# Endpoints for the bridge
# ---------------------------------------------------------------------------------------------


def active_analyzer(code):
	name = frappe.db.get_value("Lab Analyzer", {"name": (code or "").strip(), "enabled": 1}, "name")
	return frappe.get_doc("Lab Analyzer", name) if name else None


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=3000, seconds=60 * 60)
def receive_message(analyzer: str | None = None):
	"""POST /api/method/shifa.connect.lab_interface.receive_message?analyzer=CODE
	Authorization: Bearer <Lab Interface Token>. Body: the analyzer's message as sent."""
	if not authorized("lab"):
		return respond({"error": "unauthorized"}, 401)
	with as_system():
		lab_analyzer = active_analyzer(analyzer)
		if not lab_analyzer:
			return respond({"error": "unknown analyzer"}, 404)
		if lab_analyzer.protocol == protocols.JSON:
			payload = json_body()
			if payload is None:
				return respond({"error": "invalid json"}, 400)
		else:
			payload = raw_body()
		message = receive(lab_analyzer, payload)
		result = {"message": message.name, "state": message.message_status, "results": message.result_count}
		if lab_analyzer.protocol == protocols.HL7:
			result["ack"] = protocols.hl7_ack(payload, "AE" if message.message_status == ERROR else "AA")
		if message.message_type == QUERY and lab_analyzer.host_query:
			orders = []
			for sample_id in filter(None, (s.strip() for s in (message.samples or "").split(","))):
				sample = find_sample(sample_id)
				if sample:
					orders.append(order_for(lab_analyzer, sample)["astm"])
			result["orders"] = orders
		return respond(result)


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=3000, seconds=60 * 60)
def orders(analyzer: str | None = None, sample_id: str | None = None):
	"""Host query in JSON: GET …/shifa.connect.lab_interface.orders?analyzer=CODE&sample_id=BARCODE"""
	if not authorized("lab"):
		return respond({"error": "unauthorized"}, 401)
	with as_system():
		lab_analyzer = active_analyzer(analyzer)
		sample = find_sample(sample_id)
		if not lab_analyzer or not sample:
			return respond({"error": "not found"}, 404)
		return respond(order_for(lab_analyzer, sample))
