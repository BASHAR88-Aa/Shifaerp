"""HL7 v2.3 for the radiology interface, as the Odoo suite writes and reads it: the ORM^O01 order
sent to the RIS/PACS interface engine, and the ORU^R01 report that comes back. Pure functions."""

import re
import uuid
from datetime import datetime

UID_ROOT_PATTERN = re.compile(r"^(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*))*$")
UID_MAX = 64


def escape(value):
	value = str(value or "")
	for char, code in (("\\", "\\E\\"), ("|", "\\F\\"), ("^", "\\S\\"), ("&", "\\T\\"), ("~", "\\R\\")):
		value = value.replace(char, code)
	return value.replace("\r", " ").replace("\n", " ")


def unescape(value):
	for code, char in (("\\F\\", "|"), ("\\S\\", "^"), ("\\T\\", "&"), ("\\R\\", "~"), ("\\E\\", "\\"), ("\\.br\\", "\n")):
		value = value.replace(code, char)
	return value


def person_name(name):
	"""DICOM and HL7 person name: Family^Given, the last word taken as the family name."""
	parts = (name or "").split()
	if len(parts) < 2:
		return name or ""
	return "%s^%s" % (parts[-1], " ".join(parts[:-1]))


def hl7_name(name):
	"""A person name in an HL7 field: each part escaped, the ^ between them kept."""
	return "^".join(escape(part) for part in person_name(name).split("^"))


def valid_uid_root(root):
	return bool(root) and len(root) <= 40 and bool(UID_ROOT_PATTERN.match(root))


def study_uid(root=None):
	"""A DICOM Study Instance UID. Without a registered root: 2.25 followed by a UUID as an integer
	(ISO/IEC 9834-8), as the Odoo suite builds it. With the hospital's root: the root followed by
	the UUID's digits, kept within DICOM's 64 characters."""
	number = str(uuid.uuid4().int)
	if not root:
		return "2.25." + number
	room = UID_MAX - len(root) - 1
	return "%s.%s" % (root, number[:room])


def sex_code(sex):
	return {"Male": "M", "Female": "F"}.get(sex or "", "O")


def build_orm(order, control="NW", now=None):
	"""ORM^O01 for one imaging order. `order` holds plain values: accession, study_uid, order_id,
	patient_id, patient_name, birth_date (date or None), sex, address, phone, inpatient (bool),
	doctor_id, doctor_name, scheduled (datetime), priority (stat/urgent/routine), exam_code,
	exam_name, modality, clinical_info, facility."""
	e = escape
	now = (now or datetime.now()).strftime("%Y%m%d%H%M%S")
	scheduled = (order.get("scheduled") or datetime.now()).strftime("%Y%m%d%H%M%S")
	priority = {"stat": "S", "urgent": "A"}.get(order.get("priority"), "R")
	birth = order["birth_date"].strftime("%Y%m%d") if order.get("birth_date") else ""
	accession = e(order.get("accession"))
	doctor = "%s^%s" % (e(order.get("doctor_id")), hl7_name(order.get("doctor_name")))
	segments = [
		"MSH|^~\\&|SHIFA_HMS|%s|RIS|PACS|%s||ORM^O01|%s|P|2.3|||||IRQ|UNICODE UTF-8"
		% (e(order.get("facility") or "HOSPITAL"), now, accession),
		"PID|1||%s^^^HMS^MR||%s||%s|%s|||%s||%s"
		% (
			e(order.get("patient_id")),
			hl7_name(order.get("patient_name")),
			birth,
			sex_code(order.get("sex")),
			e(order.get("address")),
			e(order.get("phone")),
		),
		"PV1|1|%s|||||%s" % ("I" if order.get("inpatient") else "O", doctor),
		"ORC|%s|%s|%s||SC||^^^%s^^%s" % (control, e(order.get("order_id")), accession, scheduled, priority),
		"OBR|1|%s|%s|%s^%s^L|||%s|||||||||%s||%s|%s|||||%s||||%s"
		% (
			e(order.get("order_id")),
			accession,
			e(order.get("exam_code")),
			e(order.get("exam_name")),
			scheduled,
			doctor,
			accession,
			accession,
			e(order.get("modality")),
			e(order.get("clinical_info")),
		),
		"ZDS|%s^SHIFA^Application^DICOM" % e(order.get("study_uid")),
	]
	return "\r".join(segments) + "\r"


def parse_message(message):
	"""{segment id: [fields, …]}, repeated segments kept in order."""
	message = (message or "").strip("\x0b\x1c\r\n ").replace("\r\n", "\r").replace("\n", "\r")
	segments = {}
	for line in filter(None, (part.strip() for part in message.split("\r"))):
		parts = line.split("|")
		segments.setdefault(parts[0], []).append(parts)
	return segments


def _get(fields, index):
	return fields[index] if len(fields) > index else ""


def _html(lines):
	text = "\n".join(lines)
	return "".join("<p>%s</p>" % re.sub(r"[<>]", "", line) for line in text.split("\n") if line)


def parse_oru_report(message):
	"""An ORU^R01 radiology report: accession (OBR-3, else OBR-2), findings and impression (OBX whose
	identifier holds IMP), final when OBR-25 is F or C, the radiologist from OBR-32."""
	segments = parse_message(message)
	obr = (segments.get("OBR") or [[]])[0]
	accession = _get(obr, 3).split("^")[0] or _get(obr, 2).split("^")[0]
	status = _get(obr, 25)
	radiologist = _get(obr, 32).split("^")[0] if _get(obr, 32) else ""
	findings, impression = [], []
	for obx in segments.get("OBX", []):
		identifier = _get(obx, 3).upper()
		text = unescape(_get(obx, 5).replace("~", "\n"))
		(impression if "IMP" in identifier else findings).append(text)
	return {
		"accession": accession,
		"findings": _html(findings),
		"impression": _html(impression),
		"final": status in ("F", "C"),
		"radiologist": radiologist,
		"control_id": _get((segments.get("MSH") or [[]])[0], 9),
	}
