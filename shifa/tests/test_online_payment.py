"""Online payment by ZainCash and Qi Card with every provider call mocked: the link on the invoice,
the hosted checkout, the signed notices (a bad signature or a wrong amount is refused, a repeated
notice changes nothing) and the Payment Entry that settles the invoice, with the Odoo suite's
test values."""

import base64
import hashlib
import hmac
import json
import time
from unittest.mock import MagicMock, patch

import frappe
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from frappe.tests import IntegrationTestCase
from frappe.utils import flt

from shifa.connect import payments
from shifa.connect.payments import create_payment_link, decode_hs256
from shifa.setup.connect import QICARD_MODE_OF_PAYMENT, ZAINCASH_MODE_OF_PAYMENT, setup_connections
from shifa.setup.outpatient import setup_outpatient
from shifa.tests.test_accounts import make_invoice, make_patient, make_practitioner

REQUEST = "shifa.connect.payments.requests.request"
JWT_SECRET = "jwt-secret"


def make_jwt(payload, secret=JWT_SECRET):
	enc = lambda data: base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()
	head, body = enc({"alg": "HS256", "typ": "JWT"}), enc(payload)
	sig = base64.urlsafe_b64encode(hmac.new(secret.encode(), f"{head}.{body}".encode(), hashlib.sha256).digest())
	return f"{head}.{body}.{sig.rstrip(b'=').decode()}"


def fake_response(data, status=200):
	r = MagicMock(status_code=status, text=json.dumps(data))
	r.json.return_value = data
	return r


def call_webhook(fn, body, signature=None):
	frappe.local.response = frappe._dict()
	with patch("shifa.connect.payments.request_json", return_value=body), patch(
		"frappe.get_request_header", return_value=signature
	):
		fn()
	return frappe.local.response.get("http_status_code") or 200


def configure(**values):
	settings = frappe.get_single("Shifa Settings")
	settings.update(
		{
			"payment_public_url": "https://hospital.test",
			"zaincash_mode": "Test (UAT)",
			"zaincash_api_url": "",
			"zaincash_client_id": "cid",
			"zaincash_client_secret": "csecret",
			"zaincash_api_key": JWT_SECRET,
			"qicard_mode": "Test (UAT)",
			"qicard_api_url": "",
			"qicard_username": "u",
			"qicard_password": "p",
			"qicard_terminal_id": "123",
			"qicard_public_key": "",
			**values,
		}
	)
	settings.flags.ignore_mandatory = True
	settings.save(ignore_permissions=True)


class TestOnlinePayment(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_outpatient()
		setup_connections()
		cls.practitioner = make_practitioner()

	def setUp(self):
		configure()
		self.patient = make_patient()
		frappe.db.set_value("Patient", self.patient.name, "mobile", "07701234567")
		self.invoice = make_invoice(self.patient, self.practitioner, 25000)

	def link(self):
		return frappe.get_doc("Online Payment Transaction", create_payment_link(self.invoice.name)["name"])

	def start_zaincash(self, txn, reference="ZC-1"):
		with patch(
			REQUEST,
			side_effect=[
				fake_response({"access_token": "abc"}),
				fake_response({"transactionDetails": {"transactionId": reference}, "redirectUrl": f"https://pg-uat.zaincash.iq/pay/{reference}"}),
			],
		) as req:
			url = payments.start(txn, payments.ZAINCASH)
		txn.reload()
		return url, req

	def payment_entries(self):
		return frappe.get_all(
			"Payment Entry Reference",
			filters={"reference_doctype": "Sales Invoice", "reference_name": self.invoice.name, "docstatus": 1},
			pluck="parent",
		)

	def test_jwt(self):
		token = make_jwt({"currentStatus": "SUCCESS", "exp": time.time() + 60})
		self.assertEqual(decode_hs256(token, JWT_SECRET)["currentStatus"], "SUCCESS")
		self.assertRaises(ValueError, decode_hs256, token, "other")
		self.assertRaises(ValueError, decode_hs256, make_jwt({"exp": time.time() - 3600}), JWT_SECRET)
		self.assertRaises(ValueError, decode_hs256, "not-a-token", JWT_SECRET)

	def test_link_amount_from_invoice_and_qr(self):
		result = create_payment_link(self.invoice.name)
		self.assertEqual(result["amount"], 25000)
		self.assertTrue(result["url"].startswith("https://hospital.test/pay?ref="))
		self.assertTrue(result["qr"].startswith("data:image/svg+xml;base64,"))
		self.assertEqual(create_payment_link(self.invoice.name)["name"], result["name"])  # the same open link
		self.assertEqual(set(result["providers"]), {"ZainCash", "Qi Card"})
		context = payments.page_context(result["url"].split("ref=")[1])
		self.assertEqual(context.amount, 25000)
		self.assertEqual(context.invoice, self.invoice.name)
		self.assertIsNone(payments.page_context("wrong-token-wrong-token-wrong"))

	def test_zaincash_webhook_pays_once(self):
		txn = self.link()
		url, req = self.start_zaincash(txn)
		self.assertEqual(url, "https://pg-uat.zaincash.iq/pay/ZC-1")
		self.assertEqual(req.call_args_list[0].args[1], "https://pg-api-uat.zaincash.iq/oauth2/token")
		init = req.call_args_list[1].kwargs["json"]
		self.assertEqual(init["amount"], {"value": "25000", "currency": "IQD"})
		self.assertEqual(init["customer"], {"phone": "9647701234567"})
		self.assertEqual(init["orderId"], txn.name)
		self.assertIn(f"ref={txn.access_token}", init["redirectUrls"]["successUrl"])
		self.assertEqual(req.call_args_list[1].kwargs["headers"]["Authorization"], "Bearer abc")
		self.assertEqual(txn.status, "Pending")

		token = make_jwt({"eventType": "STATUS_CHANGED", "transactionId": "ZC-1", "currentStatus": "SUCCESS", "amount": 25000})
		self.assertEqual(call_webhook(payments.zaincash_webhook, {"webhook_token": token}), 200)
		txn.reload()
		self.assertEqual(txn.status, "Paid")
		pe = frappe.get_doc("Payment Entry", txn.payment_entry)
		self.assertEqual(pe.docstatus, 1)
		self.assertEqual(pe.mode_of_payment, ZAINCASH_MODE_OF_PAYMENT)
		self.assertEqual(flt(pe.paid_amount), 25000)
		self.assertEqual(pe.reference_no, "ZC-1")
		self.assertEqual(flt(frappe.db.get_value("Sales Invoice", self.invoice.name, "outstanding_amount")), 0)

		# the provider repeats its notice: nothing more is booked
		self.assertEqual(call_webhook(payments.zaincash_webhook, {"webhook_token": token}), 200)
		self.assertEqual(len(self.payment_entries()), 1)
		self.assertEqual(frappe.db.get_value("Online Payment Transaction", txn.name, "payment_entry"), pe.name)

	def test_bad_signature_and_wrong_amount_refused(self):
		txn = self.link()
		self.start_zaincash(txn, "ZC-2")
		forged = make_jwt({"transactionId": "ZC-2", "currentStatus": "SUCCESS"}, "guessed-secret")
		self.assertEqual(call_webhook(payments.zaincash_webhook, {"webhook_token": forged}), 401)
		self.assertEqual(call_webhook(payments.zaincash_webhook, {"status": "SUCCESS", "transactionId": "ZC-2"}), 401)
		self.assertEqual(frappe.db.get_value("Online Payment Transaction", txn.name, "status"), "Pending")
		short = make_jwt({"transactionId": "ZC-2", "currentStatus": "SUCCESS", "amount": {"value": "1000", "currency": "IQD"}})
		call_webhook(payments.zaincash_webhook, {"webhook_token": short})
		txn.reload()
		self.assertEqual(txn.status, "Pending")
		self.assertIn("does not match", txn.last_message)
		self.assertFalse(self.payment_entries())

	def test_return_with_token_of_another_payment_asks_provider(self):
		txn = self.link()
		self.start_zaincash(txn, "ZC-3")
		other = make_jwt({"transactionId": "ZC-OTHER", "currentStatus": "SUCCESS"})
		frappe.local.response = frappe._dict()
		with patch(REQUEST, side_effect=[fake_response({"access_token": "abc"}), fake_response({"transactionDetails": {"currentStatus": "PENDING"}})]) as req:
			payments.payment_return(txn.access_token, token=other)
		self.assertTrue(req.call_args_list[1].args[1].endswith("/transaction/inquiry/ZC-3"))
		self.assertEqual(frappe.db.get_value("Online Payment Transaction", txn.name, "status"), "Pending")
		self.assertEqual(frappe.local.response.location, f"/pay?ref={txn.access_token}")
		# the provider's own inquiry says paid
		with patch(REQUEST, side_effect=[fake_response({"access_token": "abc"}), fake_response({"transactionDetails": {"currentStatus": "SUCCESS"}})]):
			payments.payment_return(txn.access_token)
		self.assertEqual(frappe.db.get_value("Online Payment Transaction", txn.name, "status"), "Paid")
		self.assertEqual(len(self.payment_entries()), 1)

	def test_amount_follows_what_is_left(self):
		from shifa.accounts.payments import receive_payment

		txn = self.link()
		receive_payment(self.patient.name, 5000, self.invoice.company, "Cash", sales_invoice=self.invoice.name)
		self.start_zaincash(txn, "ZC-4")
		self.assertEqual(flt(txn.amount), 20000)
		token = make_jwt({"transactionId": "ZC-4", "currentStatus": "SUCCESS", "amount": 20000})
		call_webhook(payments.zaincash_webhook, {"webhook_token": token})
		self.assertEqual(flt(frappe.db.get_value("Sales Invoice", self.invoice.name, "outstanding_amount")), 0)

	def test_qicard_signed_notice(self):
		key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
		pem = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
		configure(qicard_public_key=pem)
		txn = self.link()
		with patch(REQUEST, return_value=fake_response({"paymentId": "QI-9", "formUrl": "https://qi/form/9", "status": "CREATED"})) as req:
			self.assertEqual(payments.start(txn, payments.QICARD), "https://qi/form/9")
		self.assertEqual(req.call_args.args[1], "https://uat-sandbox-3ds-api.qi.iq/api/v1/payment")
		headers = req.call_args.kwargs["headers"]
		self.assertEqual(headers["X-Terminal-Id"], "123")
		self.assertEqual(headers["Authorization"], "Basic " + base64.b64encode(b"u:p").decode())
		self.assertEqual(req.call_args.kwargs["json"]["amount"], 25000)
		self.assertEqual(req.call_args.kwargs["json"]["notificationUrl"], "https://hospital.test/api/method/shifa.connect.payments.qicard_webhook")

		body = {"paymentId": "QI-9", "amount": 25000, "currency": "IQD", "creationDate": "2026-12-15T10:00:00", "status": "SUCCESS"}
		signature = base64.b64encode(key.sign(b"QI-9|25000.000|IQD|2026-12-15T10:00:00|SUCCESS", padding.PKCS1v15(), hashes.SHA256())).decode()
		self.assertEqual(call_webhook(payments.qicard_webhook, dict(body, amount=1), signature), 401)
		self.assertEqual(call_webhook(payments.qicard_webhook, body, "bm90LWEtc2lnbmF0dXJl"), 401)
		self.assertEqual(frappe.db.get_value("Online Payment Transaction", txn.name, "status"), "Pending")
		self.assertEqual(call_webhook(payments.qicard_webhook, body, signature), 200)
		self.assertEqual(call_webhook(payments.qicard_webhook, body, signature), 200)
		txn.reload()
		self.assertEqual(txn.status, "Paid")
		self.assertEqual(frappe.db.get_value("Payment Entry", txn.payment_entry, "mode_of_payment"), QICARD_MODE_OF_PAYMENT)
		self.assertEqual(len(self.payment_entries()), 1)

	def test_qicard_without_key_never_trusts_the_notice(self):
		txn = self.link()
		with patch(REQUEST, return_value=fake_response({"paymentId": "QI-10", "formUrl": "https://qi/form/10"})):
			payments.start(txn, payments.QICARD)
		with patch(REQUEST, return_value=fake_response({"paymentId": "QI-10", "status": "FAILED"})) as req:
			self.assertEqual(call_webhook(payments.qicard_webhook, {"paymentId": "QI-10", "status": "SUCCESS"}), 200)
		self.assertTrue(req.call_args.args[1].endswith("/payment/QI-10/status"))
		self.assertEqual(frappe.db.get_value("Online Payment Transaction", txn.name, "status"), "Failed")
		self.assertFalse(self.payment_entries())

	def test_not_configured_or_disabled(self):
		configure(zaincash_client_secret="", zaincash_api_key="", qicard_mode="Disabled")
		# setting an empty password keeps the old one: remove them
		from frappe.utils.password import remove_encrypted_password

		for field in ("zaincash_client_secret", "zaincash_api_key"):
			remove_encrypted_password("Shifa Settings", "Shifa Settings", field)
		frappe.clear_document_cache("Shifa Settings", "Shifa Settings")
		txn = self.link()
		self.assertEqual(payments.available_providers(), [])  # Qi Card disabled, ZainCash without its keys
		with patch(REQUEST) as req:
			self.assertRaises(payments.GatewayError, payments.start, txn, payments.ZAINCASH)
		req.assert_not_called()
		frappe.local.response = frappe._dict()
		self.assertRaises(frappe.ValidationError, payments.start_payment, txn.access_token, "Qi Card")
		self.assertEqual(call_webhook(payments.zaincash_webhook, {"webhook_token": make_jwt({"transactionId": "x"})}), 401)

	def test_paid_or_return_invoice_refused(self):
		from shifa.accounts.payments import receive_payment

		receive_payment(self.patient.name, 25000, self.invoice.company, "Cash", sales_invoice=self.invoice.name)
		self.assertRaises(frappe.ValidationError, create_payment_link, self.invoice.name)


def render_page(path, **params):
	"""A website page as a visitor gets it: (status code, HTML)."""
	from urllib.parse import urlencode

	from frappe.utils import set_request
	from frappe.website.serve import get_response

	set_request(method="GET", path=path, query_string=urlencode(params))
	frappe.local.form_dict = frappe._dict(params)
	try:
		response = get_response(path)
		return response.status_code, response.get_data(as_text=True)
	finally:
		frappe.local.request = None
		frappe.local.form_dict = frappe._dict()


class TestPaymentPage(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_outpatient()
		setup_connections()

	def test_pay_page(self):
		configure()
		patient = make_patient()
		invoice = make_invoice(patient, make_practitioner(), 25000)
		ref = create_payment_link(invoice.name)["url"].split("ref=")[1]
		frappe.set_user("Guest")
		try:
			status, html = render_page("/pay", ref=ref)
			self.assertEqual(status, 200)
			self.assertIn("25,000", html)
			self.assertIn(invoice.name, html)
			self.assertIn("shifa.connect.payments.start_payment", html)
			self.assertEqual(render_page("/pay", ref="x" * 40)[0], 404)
		finally:
			frappe.set_user("Administrator")
