"""High / low marks on lab results, read from the normal range text the lab already types.

Ranges look like "70 - 110", "70-110 mg/dL", "< 5", "> 60" or "up to 40"; anything else
(text results, ranges by age written out in words) gets no mark rather than a wrong one.
"""

import json
import re

import frappe

NUMBER = r"[-+]?\d+(?:\.\d+)?"
ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")


def _number(text):
	text = (text or "").translate(ARABIC_DIGITS).replace(",", "").strip()
	return float(text) if re.fullmatch(NUMBER, text) else None


def _range(text):
	text = (text or "").translate(ARABIC_DIGITS).replace(",", "").strip()
	match = re.match(rf"^\s*({NUMBER})\s*(?:-|–|to|الى|إلى)\s*({NUMBER})", text, re.I)
	if match:
		low, high = float(match.group(1)), float(match.group(2))
		return (low, high) if low <= high else (None, None)
	match = re.match(rf"^\s*(?:<|<=|≤|up to|less than|اقل من|أقل من)\s*({NUMBER})", text, re.I)
	if match:
		return None, float(match.group(1))
	match = re.match(rf"^\s*(?:>|>=|≥|more than|greater than|اكثر من|أكثر من)\s*({NUMBER})", text, re.I)
	if match:
		return float(match.group(1)), None
	return None, None


def result_flag(result_value, normal_range):
	""""H", "L" or "" for one result."""
	value = _number(result_value)
	if value is None:
		return ""
	low, high = _range(normal_range)
	if high is not None and value > high:
		return "H"
	if low is not None and value < low:
		return "L"
	return ""


@frappe.whitelist()
def result_flags(rows):
	"""Marks for the Lab Test screen: rows is a list of [result_value, normal_range]."""
	if isinstance(rows, str):
		rows = json.loads(rows)
	return [result_flag(value, normal_range) for value, normal_range in rows]
