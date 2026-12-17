"""Laboratory analyzer messages: ASTM E1381/E1394 and HL7 v2 ORU^R01, as the Odoo suite reads and
writes them. Pure functions on text, without the database, so the bridge's messages can be tested
on their own.

A parsed message is (samples, queries):
    samples: [{"sample_id": "…", "results": [{"code", "value", "unit", "flag"}, …]}, …]
    queries: sample ids the analyzer asked about (ASTM Q records, the host query)
"""

import re
from datetime import datetime

STX, ETX, ETB, EOT, ENQ, ACK, NAK, CR, LF = "\x02", "\x03", "\x17", "\x04", "\x05", "\x06", "\x15", "\r", "\n"
VT, FS = "\x0b", "\x1c"
FRAME_SIZE = 240

ASTM, HL7, JSON = "ASTM", "HL7", "JSON"


def component(field, index, sep="^"):
	parts = (field or "").split(sep)
	return parts[index].strip() if len(parts) > index else ""


def _get(fields, index):
	return fields[index] if len(fields) > index else ""


# ---------------------------------------------------------------------------------------------
# ASTM
# ---------------------------------------------------------------------------------------------


def checksum(body):
	"""E1381 checksum: the sum of the frame's bytes after STX up to and including ETX/ETB, modulo 256,
	as two upper-case hex digits."""
	return "%02X" % (sum(body.encode("latin-1", "replace")) % 256)


def frame_astm(message):
	"""Wrap a message in numbered E1381 frames (240 characters at most, frame numbers 1-7 then 0)."""
	chunks = [message[i : i + FRAME_SIZE] for i in range(0, len(message), FRAME_SIZE)] or [""]
	frames = []
	for index, chunk in enumerate(chunks):
		end = ETX if index == len(chunks) - 1 else ETB
		body = "%d%s%s" % ((index + 1) % 8, chunk, end)
		frames.append(STX + body + checksum(body) + CR + LF)
	return frames


def check_frames(data):
	"""Frames whose checksum is wrong: [(frame number, expected, received)]."""
	bad = []
	for match in re.finditer(r"\x02(.*?[\x03\x17])([0-9A-Fa-f]{2})", data, re.S):
		body, received = match.group(1), match.group(2).upper()
		if checksum(body) != received:
			bad.append((body[:1], checksum(body), received))
	return bad


def strip_astm_frames(data):
	"""The records without the E1381 framing (STX, frame number, ETB/ETX, checksum, CR LF, ENQ, EOT, ACK)."""
	if STX not in data:
		return data.replace(ENQ, "").replace(EOT, "").replace(ACK, "")
	text = []
	for frame in re.findall(r"\x02(.*?)[\x03\x17]", data, re.S):
		if frame and frame[0].isdigit():
			frame = frame[1:]
		text.append(frame)
	return "".join(text)


def astm_records(data):
	text = strip_astm_frames(data).replace(CR + LF, CR).replace(LF, CR)
	records = []
	for line in filter(None, (part.strip() for part in text.split(CR))):
		line = re.sub(r"^\d(?=[HPOQRCLM]\|)", "", line)  # a frame number left on the record
		records.append(line.split("|"))
	return records


def parse_astm(data):
	"""H/P/O/R/Q/L records. The sample id is the O record's specimen id (field 3, else 4), the test
	code the fourth component of the R record's universal test id (^^^WBC), else its first."""
	samples, queries, current = [], [], None
	for fields in astm_records(data):
		record_type = fields[0][-1:] if fields[0] else ""
		if record_type == "O":
			sample_id = component(_get(fields, 2), 0) or component(_get(fields, 3), 0)
			current = {"sample_id": sample_id, "results": []}
			samples.append(current)
		elif record_type == "R" and current is not None:
			universal_id = _get(fields, 2)
			current["results"].append(
				{
					"code": component(universal_id, 3) or component(universal_id, 0),
					"value": component(_get(fields, 3), 0),
					"unit": _get(fields, 4),
					"flag": _get(fields, 6),
				}
			)
		elif record_type == "Q":
			sample_id = component(_get(fields, 2), 1) or component(_get(fields, 2), 0)
			if sample_id:
				queries.append(sample_id)
	return samples, queries


def build_astm_order(sample_id, codes, patient_id="", patient_name="", birth_date=None, sex=None, urgent=False, now=None):
	"""The order that answers a host query: one O record with every mapped test code."""
	now = (now or datetime.now()).strftime("%Y%m%d%H%M%S")
	tests = "\\".join("^^^%s" % code for code in codes)
	birth = birth_date.strftime("%Y%m%d") if birth_date else ""
	sex = {"Male": "M", "Female": "F", "M": "M", "F": "F"}.get(sex or "", "U")
	clean = lambda value: (value or "").replace("|", " ").replace("^", " ").replace("\\", " ")
	records = [
		"H|\\^&|||SHIFA_HMS|||||||P|1|%s" % now,
		"P|1||%s||%s||%s|%s" % (clean(patient_id), clean(patient_name), birth, sex),
		"O|1|%s||%s|%s|%s||||||N||||||||||||O" % (clean(sample_id), tests, "S" if urgent else "R", now),
		"L|1|N",
	]
	return CR.join(records) + CR


# ---------------------------------------------------------------------------------------------
# HL7 v2
# ---------------------------------------------------------------------------------------------


def unwrap_mllp(data):
	return (data or "").strip("\x0b\x1c\r\n ").replace("\r\n", "\r").replace("\n", "\r")


def parse_hl7_oru(data):
	"""ORU^R01: an OBR per sample (filler order number, else placer), SPM when OBR has none, and an
	OBX per result (code, value, unit, abnormal flag)."""
	samples, current = [], None
	for line in filter(None, (part.strip() for part in unwrap_mllp(data).split(CR))):
		fields = line.split("|")
		segment = fields[0]
		if segment == "OBR":
			sample_id = component(_get(fields, 3), 0) or component(_get(fields, 2), 0)
			current = {"sample_id": sample_id, "results": []}
			samples.append(current)
		elif segment == "SPM" and current is not None and not current["sample_id"]:
			current["sample_id"] = component(_get(fields, 2), 0)
		elif segment == "OBX":
			if current is None:
				current = {"sample_id": "", "results": []}
				samples.append(current)
			current["results"].append(
				{
					"code": component(_get(fields, 3), 0),
					"value": component(_get(fields, 5), 0),
					"unit": component(_get(fields, 6), 0),
					"flag": _get(fields, 8),
				}
			)
	return samples, []


def hl7_control_id(data):
	msh = next((line for line in unwrap_mllp(data).split(CR) if line.startswith("MSH")), "")
	return _get(msh.split("|"), 9)


def hl7_ack(data, code="AA", now=None):
	control_id = hl7_control_id(data)
	now = (now or datetime.now()).strftime("%Y%m%d%H%M%S")
	return "MSH|^~\\&|SHIFA_HMS||||%s||ACK|%s|P|2.3\rMSA|%s|%s\r" % (now, control_id, code, control_id)


# ---------------------------------------------------------------------------------------------


def parse_json(data):
	samples = data.get("samples") if isinstance(data, dict) and "samples" in data else [data]
	return [
		{"sample_id": str((s or {}).get("sample_id") or ""), "results": list((s or {}).get("results") or [])}
		for s in samples
		if isinstance(s, dict)
	], []


def parse(protocol, data):
	if protocol == HL7:
		return parse_hl7_oru(data)
	if protocol == JSON:
		return parse_json(data)
	return parse_astm(data)


def convert(value, factor=1.0, decimals=-1):
	"""An analyzer value in the hospital's unit: multiplied by the factor and rounded to the
	decimals (-1 keeps it as sent). Text such as "Positive" or ">500" is kept as it is."""
	text = (value or "").strip()
	try:
		number = float(text.replace(",", "."))
	except ValueError:
		return text
	number *= factor or 1.0
	if decimals is not None and decimals >= 0:
		return f"{number:.{int(decimals)}f}"
	return f"{number:g}"
