"""Bearer tokens for the machines that talk to Shifa: the lab bridge and the PACS or interface engine.

Each token is a Password field in Shifa Settings; a request is accepted only when its
"Authorization: Bearer …" matches in constant time. The endpoints are rate limited, and they find
the patient's record by the sample barcode or the accession number alone."""

import hmac
import json
import secrets

import frappe
from frappe import _
from werkzeug.wrappers import Response

SETTINGS = "Shifa Settings"
TOKEN_FIELDS = {"lab": "lab_interface_token", "radiology": "radiology_api_token"}


def bearer():
	header = frappe.get_request_header("Authorization") or ""
	return header[7:].strip() if header[:7].lower() == "bearer " else ""


def authorized(kind):
	"""True when the request carries the token of this kind. No token set: nothing is accepted."""
	expected = frappe.get_single(SETTINGS).get_password(TOKEN_FIELDS[kind], raise_exception=False)
	given = bearer()
	if not expected or not given:
		return False
	return hmac.compare_digest(expected.encode(), given.encode())


def respond(data, status=200):
	"""The body as it is (a list for the worklist, not wrapped under "message"), as the bridge and
	the interface engines expect it."""
	return Response(json.dumps(data, ensure_ascii=False, default=str), status=status, mimetype="application/json")


def raw_body():
	return frappe.request.get_data(as_text=True) if getattr(frappe.local, "request", None) else ""


def json_body():
	try:
		data = json.loads(raw_body() or "{}")
	except ValueError:
		return None
	return data


@frappe.whitelist(methods=["POST"])
def generate_token(kind: str) -> str:
	"""Shifa Settings > Generate Token: a new random token, saved and shown once to copy into the
	bridge or the PACS."""
	frappe.only_for("System Manager")
	if kind not in TOKEN_FIELDS:
		frappe.throw(_("Unknown token"))
	token = secrets.token_urlsafe(32)
	settings = frappe.get_single(SETTINGS)
	settings.set(TOKEN_FIELDS[kind], token)
	settings.flags.ignore_mandatory = True
	settings.save()
	return token
