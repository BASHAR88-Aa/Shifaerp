"""Online payment of a patient's invoice by ZainCash or Qi Card, as the Odoo suite does it.

"Payment Link" on a submitted patient invoice makes an Online Payment Transaction for what is left
on the invoice, with a secret link and its QR code. The link opens the public /pay page, where the
patient picks ZainCash or Qi Card and is sent to the provider's hosted checkout:

- ZainCash API v2: an OAuth2 client-credentials token, then "transaction/init" with the amount in
  dinars and the return address; the provider sends the patient back with a JWT signed (HS256) with
  the merchant's API key, and posts the same kind of signed token to the webhook. Status inquiry by
  transaction id.
- Qi Card 3DS: Basic authentication with the terminal id, "/payment" with the amount and the return
  and notification addresses; the notice is signed with Qi Card's RSA key (SHA-256 over
  paymentId|amount|currency|creationDate|status). Without the key a notice is never trusted and the
  payment is asked from Qi Card instead.

Nothing the browser sends is trusted: the amount is fixed here from the invoice, a status is taken
only from a verified signature or from the provider's own status inquiry, and a signed amount that
differs from the transaction is refused. A paid transaction makes one submitted Payment Entry into
the gateway's mode of payment, allocated to the invoice (anything the invoice no longer owes stays
on the patient's account as an advance), however many times the provider repeats the notice."""

import base64
import json
import secrets
import uuid

import frappe
import requests
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import flt, get_url, now_datetime, nowdate

from shifa.connect.whatsapp import normalize_phone

SETTINGS = "Shifa Settings"
ZAINCASH = "ZainCash"
QICARD = "Qi Card"
PROVIDERS = (ZAINCASH, QICARD)
PREFIX = {ZAINCASH: "zaincash", QICARD: "qicard"}
UAT_URL = {ZAINCASH: "https://pg-api-uat.zaincash.iq", QICARD: "https://uat-sandbox-3ds-api.qi.iq/api/v1"}
TIMEOUT = 30
OPEN = ("Link Created", "Pending")
DONE, PENDING, FAILED, EXPIRED = "Paid", "Pending", "Failed", "Expired"


class GatewayError(frappe.ValidationError):
	pass


# ---------------------------------------------------------------------------------------------
# Signatures
# ---------------------------------------------------------------------------------------------


def decode_hs256(token, secret, leeway=300):
	"""Verify and decode a ZainCash HS256 JWT. Raises ValueError when it is not valid."""
	import jwt

	if not secret:
		raise ValueError("No API key")
	try:
		return jwt.decode(token or "", secret, algorithms=["HS256"], leeway=leeway, options={"verify_aud": False})
	except jwt.PyJWTError as e:
		raise ValueError(str(e)) from e


def qicard_message(payload):
	amount = payload.get("amount")
	try:
		amount = f"{float(amount):.3f}"
	except (TypeError, ValueError):
		amount = str(amount)
	return "|".join(
		[
			str(payload.get("paymentId", "")),
			amount,
			str(payload.get("currency", "")),
			str(payload.get("creationDate", "")),
			str(payload.get("status", "")),
		]
	)


def qicard_verify(payload, signature, pem):
	"""RSA-SHA256 (PKCS#1 v1.5) signature of a Qi Card notice, base64 in the X-Signature header."""
	from cryptography.exceptions import InvalidSignature
	from cryptography.hazmat.primitives import hashes, serialization
	from cryptography.hazmat.primitives.asymmetric import padding

	if not pem or not signature:
		return False
	try:
		key = serialization.load_pem_public_key(pem.strip().encode())
		key.verify(base64.b64decode(signature), qicard_message(payload).encode(), padding.PKCS1v15(), hashes.SHA256())
		return True
	except (InvalidSignature, ValueError, TypeError):
		return False


def normalise_status(status):
	status = (status or "").upper()
	if status in ("SUCCESS", "COMPLETED", "PAID"):
		return DONE
	if status in ("FAILED", "AUTHENTICATION_FAILED", "DECLINED", "CANCELED", "CANCELLED"):
		return FAILED
	if status == "EXPIRED":
		return EXPIRED
	return PENDING


# ---------------------------------------------------------------------------------------------
# Provider calls
# ---------------------------------------------------------------------------------------------


class Gateway:
	def __init__(self, provider):
		if provider not in PROVIDERS:
			frappe.throw(_("Unknown payment provider"))
		self.provider = provider
		self.prefix = PREFIX[provider]
		self.settings = frappe.get_cached_doc(SETTINGS)

	def get(self, field):
		return self.settings.get(f"{self.prefix}_{field}")

	def secret(self, field):
		return self.settings.get_password(f"{self.prefix}_{field}", raise_exception=False)

	@property
	def mode(self):
		return self.get("mode") or "Disabled"

	def is_configured(self):
		if self.mode == "Disabled":
			return False
		if self.provider == ZAINCASH:
			return bool(self.get("client_id") and self.secret("client_secret") and self.secret("api_key"))
		return bool(self.get("username") and self.secret("password") and self.get("terminal_id"))

	def base_url(self):
		if self.get("api_url"):
			return self.get("api_url").rstrip("/")
		if self.mode == "Live":
			frappe.throw(_("Enter the production API URL of {0} in Shifa Settings.").format(_(self.provider)), GatewayError)
		return UAT_URL[self.provider]

	def request(self, method, path, **kwargs):
		kwargs.setdefault("timeout", TIMEOUT)
		try:
			response = requests.request(method, self.base_url() + path, **kwargs)
		except requests.exceptions.RequestException as e:
			frappe.throw(_("Could not reach {0}: {1}").format(_(self.provider), e), GatewayError)
		try:
			data = response.json()
		except ValueError:
			data = {"raw": response.text}
		if response.status_code >= 400:
			frappe.throw(
				_("{0} error {1}: {2}").format(_(self.provider), response.status_code, json.dumps(data)[:500]), GatewayError
			)
		return data if isinstance(data, dict) else {"data": data}

	# ZainCash API v2 ---------------------------------------------------------------------
	def zaincash_token(self):
		data = self.request(
			"POST",
			"/oauth2/token",
			data={
				"grant_type": "client_credentials",
				"client_id": self.get("client_id"),
				"client_secret": self.secret("client_secret"),
				"scope": "payment:read payment:write",
			},
		)
		if not data.get("access_token"):
			frappe.throw(_("ZainCash authentication failed."), GatewayError)
		return data["access_token"]

	def zaincash_init(self, txn):
		return_url = return_url_of(txn)
		body = {
			"language": self.get("language") or "ar",
			"externalReferenceId": txn.external_reference,
			"orderId": txn.name,
			"serviceType": (self.get("service_type") or "Hospital").replace("+", " ").replace(",", " "),
			"amount": {"value": str(round(flt(txn.amount))), "currency": "IQD"},
			"redirectUrls": {"successUrl": return_url, "failureUrl": return_url},
		}
		phone = normalize_phone(frappe.db.get_value("Patient", txn.patient, "mobile")) if txn.patient else None
		if phone:
			body["customer"] = {"phone": phone}
		data = self.request(
			"POST",
			"/api/v2/payment-gateway/transaction/init",
			json=body,
			headers={"Authorization": f"Bearer {self.zaincash_token()}"},
		)
		details = data.get("transactionDetails") or data.get("data") or data
		return {
			"provider_reference": details.get("transactionId") or data.get("transactionId"),
			"redirect_url": data.get("redirectUrl") or details.get("redirectUrl"),
		}

	def zaincash_status(self, reference):
		data = self.request(
			"GET",
			f"/api/v2/payment-gateway/transaction/inquiry/{reference}",
			headers={"Authorization": f"Bearer {self.zaincash_token()}"},
		)
		details = data.get("transactionDetails") or data.get("data") or data
		return details.get("currentStatus") or details.get("status") or data.get("status"), details

	def zaincash_decode(self, token):
		return decode_hs256(token, self.secret("api_key"))

	# Qi Card -------------------------------------------------------------------------------
	def qicard_headers(self):
		basic = base64.b64encode(f"{self.get('username')}:{self.secret('password')}".encode()).decode()
		return {"Authorization": f"Basic {basic}", "X-Terminal-Id": self.get("terminal_id") or "", "Content-Type": "application/json"}

	def qicard_init(self, txn):
		body = {
			"requestId": txn.external_reference,
			"amount": round(flt(txn.amount), 2),
			"currency": "IQD",
			"locale": self.get("locale") or "ar_IQ",
			"finishPaymentUrl": return_url_of(txn),
			"notificationUrl": public_url("/api/method/shifa.connect.payments.qicard_webhook"),
			"additionalInfo": {"invoice": txn.sales_invoice or "", "reference": txn.name},
		}
		if txn.patient_name:
			names = txn.patient_name.split(" ", 1)
			info = {"firstName": names[0], "lastName": names[1] if len(names) > 1 else ""}
			phone = normalize_phone(frappe.db.get_value("Patient", txn.patient, "mobile")) if txn.patient else None
			if phone:
				info["phone"] = phone
			body["customerInfo"] = info
		data = self.request("POST", "/payment", json=body, headers=self.qicard_headers())
		return {"provider_reference": data.get("paymentId"), "redirect_url": data.get("formUrl")}

	def qicard_status(self, reference):
		data = self.request("GET", f"/payment/{reference}/status", headers=self.qicard_headers())
		return data.get("status"), data

	# Both ----------------------------------------------------------------------------------
	def init(self, txn):
		if not self.is_configured():
			frappe.throw(_("{0} is not set up yet. Please pay at the hospital cashier.").format(_(self.provider)), GatewayError)
		return self.zaincash_init(txn) if self.provider == ZAINCASH else self.qicard_init(txn)

	def fetch_status(self, txn):
		"""The provider's own answer: (normalised status, amount it reports or None)."""
		if not txn.provider_reference:
			return PENDING, None
		if self.provider == ZAINCASH:
			status, details = self.zaincash_status(txn.provider_reference)
		else:
			status, details = self.qicard_status(txn.provider_reference)
		return normalise_status(status), reported_amount(details)


def reported_amount(data):
	if not isinstance(data, dict):
		return None
	amount = data.get("amount")
	if isinstance(amount, dict):
		amount = amount.get("value")
	try:
		return flt(amount) if amount not in (None, "") else None
	except (TypeError, ValueError):
		return None


def available_providers():
	"""The providers the patient may choose: not disabled, and with their keys entered."""
	return [p for p in PROVIDERS if Gateway(p).is_configured()]


def public_url(path=""):
	base = (frappe.db.get_single_value(SETTINGS, "payment_public_url") or "").strip().rstrip("/")
	return (base + path) if base else get_url(path)


def link_of(txn):
	return public_url(f"/pay?ref={txn.access_token}")


def return_url_of(txn):
	return public_url(f"/api/method/shifa.connect.payments.payment_return?ref={txn.access_token}")


# ---------------------------------------------------------------------------------------------
# Payment link (desk)
# ---------------------------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def create_payment_link(sales_invoice: str) -> dict:
	"""The link and QR code for what is left on a submitted patient invoice. An open link for the
	same amount is given again; one for another amount (the bill changed) is cancelled."""
	invoice = frappe.get_doc("Sales Invoice", sales_invoice)
	invoice.check_permission("read")
	frappe.has_permission("Online Payment Transaction", "create", throw=True)
	if invoice.docstatus != 1 or invoice.is_return:
		frappe.throw(_("Only a submitted invoice can be paid online."))
	if not invoice.get("patient"):
		frappe.throw(_("Online payment links are for patient invoices."))
	amount = outstanding_of(invoice.name)
	if amount <= 0:
		frappe.throw(_("This invoice is already paid."))
	company_currency = frappe.get_cached_value("Company", invoice.company, "default_currency")
	if invoice.currency != "IQD" or company_currency != "IQD":
		frappe.throw(_("ZainCash and Qi Card take dinars only: the invoice must be in IQD."))

	txn_name = None
	for row in frappe.get_all(
		"Online Payment Transaction",
		filters={"sales_invoice": invoice.name, "status": ("in", OPEN)},
		fields=["name", "amount", "status"],
	):
		if abs(flt(row.amount) - amount) < 0.01 and not txn_name:
			txn_name = row.name
		elif row.status == "Link Created":
			frappe.db.set_value("Online Payment Transaction", row.name, "status", "Cancelled")
	if not txn_name:
		txn = frappe.get_doc(
			{
				"doctype": "Online Payment Transaction",
				"sales_invoice": invoice.name,
				"patient": invoice.patient,
				"customer": invoice.customer,
				"company": invoice.company,
				"amount": amount,
				"currency": "IQD",
				"status": "Link Created",
			}
		).insert(ignore_permissions=True)
	else:
		txn = frappe.get_doc("Online Payment Transaction", txn_name)
	from shifa.barcode import qr_svg

	url = link_of(txn)
	return {"name": txn.name, "url": url, "qr": qr_svg(url), "amount": flt(txn.amount), "providers": available_providers()}


def outstanding_of(sales_invoice):
	return flt(frappe.db.get_value("Sales Invoice", sales_invoice, "outstanding_amount"), 2)


def by_token(ref):
	if not ref or len(ref) < 20:
		return None
	name = frappe.db.get_value("Online Payment Transaction", {"access_token": ref}, "name")
	return frappe.get_doc("Online Payment Transaction", name) if name else None


# ---------------------------------------------------------------------------------------------
# Public flow (guests)
# ---------------------------------------------------------------------------------------------


def page_context(ref):
	"""What the public /pay page shows: never more than the hospital, the patient's name, the
	invoice number and the amount."""
	txn = by_token(ref)
	if not txn:
		return None
	return frappe._dict(
		ref=txn.access_token,
		hospital=txn.company,
		patient_name=txn.patient_name,
		invoice=txn.sales_invoice,
		amount=flt(txn.amount),
		status=txn.status,
		provider=txn.provider,
		reference=txn.provider_reference or txn.name,
		providers=available_providers(),
		error=txn.last_message if txn.status in (FAILED, EXPIRED) else None,
	)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=20, seconds=60 * 60)
def start_payment(ref: str, provider: str):
	"""The patient chose a provider on /pay: open the provider's checkout page."""
	txn = by_token(ref)
	if not txn:
		raise frappe.DoesNotExistError
	if provider not in available_providers():
		frappe.throw(_("This payment method is not available."))
	try:
		url = start(txn, provider)
	except GatewayError as e:
		frappe.db.set_value("Online Payment Transaction", txn.name, "last_message", str(e)[:500])
		frappe.clear_messages()
		return redirect(f"/pay?ref={ref}&error=1")
	return redirect(url)


def start(txn, provider):
	"""Create the transaction at the provider for the amount still owed, and return its checkout URL."""
	txn = frappe.get_doc("Online Payment Transaction", txn.name, for_update=True)
	if txn.status == DONE:
		frappe.throw(_("This payment is already completed."), GatewayError)
	if txn.status == "Cancelled":
		frappe.throw(_("This payment link is no longer valid."), GatewayError)
	owed = outstanding_of(txn.sales_invoice)
	if owed <= 0:
		frappe.throw(_("This invoice is already paid."), GatewayError)
	if txn.status == PENDING and txn.redirect_url and txn.provider == provider and abs(flt(txn.amount) - owed) < 0.01:
		return txn.redirect_url
	if txn.status == PENDING and txn.provider_reference:
		# an earlier checkout may still be paid: ask before opening another one
		status, amount = Gateway(txn.provider).fetch_status(txn)
		apply_status(txn.name, status, amount, source="inquiry")
		if frappe.db.get_value("Online Payment Transaction", txn.name, "status") == DONE:
			frappe.throw(_("This payment is already completed."), GatewayError)
		txn.reload()
	txn.amount = owed  # the bill may have been paid in part at the cashier since the link was made
	txn.provider = provider
	txn.external_reference = str(uuid.uuid4())
	result = Gateway(provider).init(txn)
	if not result.get("redirect_url"):
		frappe.throw(_("The payment provider did not return a checkout page."), GatewayError)
	txn.provider_reference = result.get("provider_reference")
	txn.redirect_url = result["redirect_url"]
	txn.status = PENDING
	txn.last_message = None
	txn.add_log(_("Checkout opened at {0} for {1}").format(_(provider), frappe.format_value(owed, {"fieldtype": "Currency", "options": "IQD"})))
	txn.save(ignore_permissions=True)
	return txn.redirect_url


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=60, seconds=60 * 60)
def payment_return(ref: str, token: str | None = None, **kwargs):
	"""The provider sends the patient back here. ZainCash adds its signed token; otherwise (or when
	it says pending) the status is asked from the provider. Then the /pay page shows the result."""
	txn = by_token(ref)
	if not txn:
		raise frappe.DoesNotExistError
	if txn.status == PENDING and txn.provider:
		gateway = Gateway(txn.provider)
		status, amount = None, None
		if txn.provider == ZAINCASH and token:
			try:
				data = gateway.zaincash_decode(token)
				if matches(txn, zaincash_refs(data)):
					status, amount = zaincash_status_of(data)
			except ValueError:
				status = None
		try:
			if status in (None, PENDING):
				status, amount = gateway.fetch_status(txn)
			apply_status(txn.name, status, amount, source="return")
		except GatewayError as e:
			frappe.db.set_value("Online Payment Transaction", txn.name, "last_message", str(e)[:500])
			frappe.clear_messages()
	return redirect(f"/pay?ref={ref}")


def zaincash_refs(data):
	details = data.get("data") if isinstance(data.get("data"), dict) else {}
	refs = [
		data.get("transactionId"), data.get("externalReferenceId"), data.get("merchantReferenceId"), data.get("orderId"),
		details.get("transactionId"), details.get("externalReferenceId"), details.get("merchantReferenceId"), details.get("orderId"),
	]
	return [str(r) for r in refs if r]


def zaincash_status_of(data):
	details = data.get("data") if isinstance(data.get("data"), dict) else {}
	status = data.get("currentStatus") or details.get("currentStatus") or data.get("status") or details.get("status")
	return normalise_status(status), reported_amount(data) if reported_amount(data) is not None else reported_amount(details)


def matches(txn, refs):
	return bool({txn.provider_reference, txn.external_reference, txn.name} & set(refs))


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=300, seconds=60 * 60)
def zaincash_webhook():
	"""ZainCash's notice: a JWT signed with the merchant's API key. Anything else is refused."""
	body = request_json()
	token = body.get("webhook_token") or body.get("token") or frappe.form_dict.get("token")
	gateway = Gateway(ZAINCASH)
	try:
		data = gateway.zaincash_decode(token)
	except ValueError:
		return respond({"error": "invalid token"}, 401)
	refs = zaincash_refs(data)
	name = None
	if refs:
		name = frappe.db.get_value(
			"Online Payment Transaction",
			{"provider": ZAINCASH, "provider_reference": ("in", refs)},
		) or frappe.db.get_value("Online Payment Transaction", {"provider": ZAINCASH, "external_reference": ("in", refs)})
	if not name:
		return respond({"error": "unknown payment"}, 404)
	status, amount = zaincash_status_of(data)
	apply_status(name, status, amount, source="webhook")
	return respond({"received": True})


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=300, seconds=60 * 60)
def qicard_webhook():
	"""Qi Card's notice, signed with its RSA key. Without the key the notice only prompts a status
	inquiry: its own status and amount are never used."""
	body = request_json()
	reference = body.get("paymentId")
	name = reference and frappe.db.get_value("Online Payment Transaction", {"provider": QICARD, "provider_reference": str(reference)})
	if not name:
		return respond({"error": "unknown payment"}, 404)
	gateway = Gateway(QICARD)
	pem = gateway.get("public_key")
	if pem:
		if not qicard_verify(body, frappe.get_request_header("X-Signature"), pem):
			return respond({"error": "invalid signature"}, 401)
		status, amount = normalise_status(body.get("status")), reported_amount(body)
	else:
		try:
			status, amount = gateway.fetch_status(frappe.get_doc("Online Payment Transaction", name))
		except GatewayError:
			frappe.clear_messages()
			return respond({"error": "status unavailable"}, 503)
	apply_status(name, status, amount, source="webhook")
	return respond({"received": True})


def request_json():
	try:
		data = json.loads(frappe.request.get_data(as_text=True) or "{}") if frappe.request else {}
	except ValueError:
		data = {}
	return data if isinstance(data, dict) else {}


def respond(data, status=200):
	frappe.local.response.update(data)
	frappe.local.response["http_status_code"] = status


def redirect(location):
	frappe.local.response["type"] = "redirect"
	frappe.local.response["location"] = location


# ---------------------------------------------------------------------------------------------
# Confirmation
# ---------------------------------------------------------------------------------------------


def apply_status(name, status, amount=None, source=None):
	"""Apply a verified status. Paid makes the Payment Entry once; pending changes nothing, and a
	transaction already paid stays paid whatever comes after."""
	txn = frappe.get_doc("Online Payment Transaction", name, for_update=True)
	if txn.status in (DONE, "Cancelled") or status == PENDING or not status:
		return txn.status
	if status == DONE and amount is not None and abs(flt(amount) - flt(txn.amount)) >= 1:
		txn.add_log(_("Refused: {0} reported {1} for a payment of {2}").format(source or "", amount, flt(txn.amount)))
		txn.last_message = _("The amount reported by the provider does not match.")
		txn.save(ignore_permissions=True)
		return txn.status
	txn.status = status
	txn.add_log(_("{0}: {1}").format(source or _("Status"), _(status)))
	if status == DONE:
		txn.paid_on = now_datetime()
		txn.payment_entry = make_payment_entry(txn)
	txn.save(ignore_permissions=True)
	return txn.status


def make_payment_entry(txn):
	"""A receipt into the gateway's account for the whole amount paid, allocated to the invoice as
	far as it is still owed; the rest stays on the patient's account as an advance."""
	if txn.payment_entry:
		return txn.payment_entry
	from erpnext.accounts.party import get_party_account

	from shifa.accounts.payments import cash_account_for

	mode = frappe.db.get_single_value(SETTINGS, f"{PREFIX[txn.provider]}_mode_of_payment")
	if not mode:
		frappe.throw(_("Choose the {0} mode of payment in Shifa Settings.").format(_(txn.provider)))
	amount = flt(txn.amount)
	owed = outstanding_of(txn.sales_invoice)
	pe = frappe.new_doc("Payment Entry")
	pe.payment_type = "Receive"
	pe.company = txn.company
	pe.posting_date = nowdate()
	pe.mode_of_payment = mode
	pe.party_type = "Customer"
	pe.party = txn.customer
	pe.paid_from = get_party_account("Customer", txn.customer, txn.company)
	pe.paid_to = cash_account_for(mode, txn.company)
	pe.paid_amount = amount
	pe.received_amount = amount
	pe.source_exchange_rate = 1
	pe.target_exchange_rate = 1
	pe.reference_no = txn.provider_reference or txn.name
	pe.reference_date = nowdate()
	pe.remarks = _("Paid online by {0}, reference {1} ({2})").format(_(txn.provider), txn.provider_reference or "-", txn.name)
	if owed > 0:
		pe.append(
			"references",
			{"reference_doctype": "Sales Invoice", "reference_name": txn.sales_invoice, "allocated_amount": min(owed, amount)},
		)
	pe.setup_party_account_field()
	pe.set_missing_values()
	pe.set_amounts()
	pe.flags.ignore_permissions = True
	pe.insert()
	pe.submit()
	return pe.name


def check_pending():
	"""Every ten minutes: ask the providers about checkouts opened in the last two days."""
	from frappe.utils import add_days

	for row in frappe.get_all(
		"Online Payment Transaction",
		filters={"status": PENDING, "provider_reference": ("is", "set"), "modified": (">=", add_days(now_datetime(), -2))},
		fields=["name", "provider"],
		limit=100,
	):
		gateway = Gateway(row.provider)
		if not gateway.is_configured():
			continue
		try:
			status, amount = gateway.fetch_status(frappe.get_doc("Online Payment Transaction", row.name))
			apply_status(row.name, status, amount, source="inquiry")
		except GatewayError:
			frappe.clear_messages()


@frappe.whitelist(methods=["POST"])
def check_status(name: str) -> str:
	txn = frappe.get_doc("Online Payment Transaction", name)
	txn.check_permission("read")
	if txn.status != PENDING or not txn.provider:
		return txn.status
	status, amount = Gateway(txn.provider).fetch_status(txn)
	return apply_status(name, status, amount, source="inquiry")


@frappe.whitelist(methods=["POST"])
def cancel_link(name: str) -> None:
	txn = frappe.get_doc("Online Payment Transaction", name)
	txn.check_permission("write")
	if txn.status in OPEN + (FAILED, EXPIRED):
		txn.status = "Cancelled"
		txn.add_log(_("Cancelled by {0}").format(frappe.session.user))
		txn.save()


def new_token():
	return secrets.token_urlsafe(32)


def new_reference():
	return str(uuid.uuid4())
