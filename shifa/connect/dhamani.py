"""Dhamani: Iraq's Health Insurance Authority (Law 22 of 2020).

The beneficiary's numbers live on the patient, the Authority's service code and tariff on each
Item (services and medicines alike), and the Authority itself is a Payer Contract marked Dhamani.
The insurer's invoice of every covered visit carries what the claim needs: the ICD-10 diagnoses,
the service date, the doctor's licence and the eligibility reference. A Dhamani Claim gathers a
month of those invoices, lists what is missing before anything is sent, and makes the electronic
claim file in JSON and Excel.

The Authority has not published its API yet, so everything works by hand through the Dhamani
portal (eligibility reference typed in, claim file uploaded). The REST connector below follows the
Odoo suite's: OAuth2 client credentials, then eligibility, claim submission and claim status at
paths set in Shifa Settings; switching Dhamani Integration to API turns it on."""

import io
import json
import re

import frappe
import requests
from frappe import _
from frappe.utils import flt, getdate, now_datetime, nowdate

SETTINGS = "Shifa Settings"
MANUAL, API = "Manual", "API"
TIMEOUT = 60
CLAIM_FORMAT = "HMS-HIA-CLAIM-1"

ELIGIBLE, NOT_ELIGIBLE, UNKNOWN = "Eligible", "Not Eligible", "Unknown"

# The Authority's answers, by encounter
PENDING, APPROVED, PARTIAL, REJECTED = "Pending", "Approved", "Partly Approved", "Rejected"
STATUS_MAP = {
	"APPROVED": APPROVED,
	"ACCEPTED": APPROVED,
	"PAID": APPROVED,
	"PARTIAL": PARTIAL,
	"PARTIALLY_APPROVED": PARTIAL,
	"REJECTED": REJECTED,
	"DENIED": REJECTED,
}

# "ذات الرئة (J18.9)": Shifa's diagnosis list carries the code in brackets at the end.
ICD_IN_NAME = re.compile(r"\(\s*([A-Z][0-9]{2}(?:\.[0-9A-Z]{1,4})?)\s*\)\s*$")
ICD_CODE = re.compile(r"^[A-Z][0-9]{2}(?:\.[0-9A-Z]{1,4})?$")


# Shifa Settings field -> the path used while it is empty (the Odoo suite's defaults)
DEFAULT_PATHS = {
	"dhamani_token_path": "/oauth/token",
	"dhamani_eligibility_path": "/api/v1/eligibility",
	"dhamani_claim_path": "/api/v1/claims",
	"dhamani_claim_status_path": "/api/v1/claims/{reference}",
}


class DhamaniError(frappe.ValidationError):
	pass


# ---------------------------------------------------------------------------------------------
# Connector
# ---------------------------------------------------------------------------------------------


def settings():
	return frappe.get_cached_doc(SETTINGS)


def path(field):
	return settings().get(field) or DEFAULT_PATHS[field]


def api_enabled():
	s = settings()
	return (s.get("dhamani_mode") or MANUAL) == API and bool(s.get("dhamani_api_url"))


def call(method, url_path, payload=None):
	"""One call to the Authority: a client-credentials token, then the request. Errors become a
	readable message for the user."""
	s = settings()
	if not api_enabled():
		frappe.throw(_("The Dhamani API is not set up. Work through the Dhamani portal, or set Dhamani Integration to API in Shifa Settings."), DhamaniError)
	base = s.dhamani_api_url.rstrip("/")
	try:
		token_response = requests.post(
			base + path("dhamani_token_path"),
			data={
				"grant_type": "client_credentials",
				"client_id": s.dhamani_client_id or "",
				"client_secret": s.get_password("dhamani_client_secret", raise_exception=False) or "",
			},
			timeout=TIMEOUT,
		)
		token_response.raise_for_status()
		token = (token_response.json() or {}).get("access_token")
		response = requests.request(
			method,
			base + (url_path or ""),
			json=payload,
			timeout=TIMEOUT,
			headers={"Authorization": f"Bearer {token}", "X-Provider-Code": s.dhamani_provider_code or ""},
		)
	except (requests.exceptions.RequestException, ValueError) as e:
		frappe.throw(_("Dhamani is not reachable: {0}").format(e), DhamaniError)
	try:
		data = response.json()
	except ValueError:
		data = {"raw": response.text}
	if response.status_code >= 400:
		frappe.throw(
			_("Dhamani error {0}: {1}").format(response.status_code, json.dumps(data, ensure_ascii=False)[:500]), DhamaniError
		)
	return data if isinstance(data, dict) else {"data": data}


# ---------------------------------------------------------------------------------------------
# Eligibility
# ---------------------------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def new_eligibility_check(patient: str) -> str:
	"""Patient > Check Dhamani Eligibility: a new check, asked from the API at once when it is on."""
	frappe.has_permission("Dhamani Eligibility Check", "create", throw=True)
	frappe.has_permission("Patient", "read", doc=patient, throw=True)
	check = frappe.get_doc({"doctype": "Dhamani Eligibility Check", "patient": patient, "method": MANUAL})
	check.insert()
	if api_enabled():
		check_eligibility(check)
	return check.name


@frappe.whitelist(methods=["POST"])
def check_with_api(name: str) -> dict:
	check = frappe.get_doc("Dhamani Eligibility Check", name)
	check.check_permission("write")
	check_eligibility(check)
	return {"result": check.result, "reference": check.reference}


def check_eligibility(check):
	patient = frappe.db.get_value(
		"Patient", check.patient, ["shifa_dhamani_beneficiary", "shifa_national_id"], as_dict=True
	)
	beneficiary = check.beneficiary_number or patient.shifa_dhamani_beneficiary
	if not beneficiary and not patient.shifa_national_id:
		frappe.throw(_("Enter the Dhamani beneficiary number or the national ID of the patient first."))
	data = call(
		"POST",
		path("dhamani_eligibility_path"),
		{
			"providerCode": settings().dhamani_provider_code,
			"beneficiaryNumber": beneficiary,
			"nationalId": patient.shifa_national_id,
			"serviceDate": nowdate(),
		},
	)
	eligible = data.get("eligible")
	if eligible is None and data.get("status"):
		eligible = str(data["status"]).upper() in ("ELIGIBLE", "ACTIVE", "VALID")
	check.update(
		{
			"method": API,
			"beneficiary_number": beneficiary,
			"result": ELIGIBLE if eligible else (NOT_ELIGIBLE if eligible is False else UNKNOWN),
			"reference": data.get("reference") or data.get("transactionId"),
			"plan_code": data.get("planCode") or data.get("plan"),
			"valid_until": data.get("validUntil") or None,
			"message": data.get("message"),
			"response": json.dumps(data, ensure_ascii=False, indent=1),
		}
	)
	check.save()
	return check


def eligibility_reference(patient, on_date=None):
	"""The reference of the patient's last check, when that check found them eligible on that day."""
	last = frappe.get_all(
		"Dhamani Eligibility Check",
		filters={"patient": patient},
		fields=["result", "reference", "valid_until"],
		order_by="check_date desc, creation desc",
		limit=1,
	)
	if not last or last[0].result != ELIGIBLE:
		return None
	if last[0].valid_until and on_date and getdate(last[0].valid_until) < getdate(on_date):
		return None
	return last[0].reference


# ---------------------------------------------------------------------------------------------
# What the insurer's invoice carries
# ---------------------------------------------------------------------------------------------


def icd_code(diagnosis):
	"""The ICD-10 code of a Diagnosis: from its name "… (J18.9)", or its codification rows."""
	match = ICD_IN_NAME.search(diagnosis or "")
	if match:
		return match.group(1)
	for code in frappe.get_all(
		"Codification Table", filters={"parenttype": "Diagnosis", "parent": diagnosis}, pluck="code", order_by="idx"
	):
		code = (code or "").strip().upper()
		if ICD_CODE.match(code):
			return code
	text = (diagnosis or "").strip().upper()
	return text if ICD_CODE.match(text) else None


def visit_encounters(invoice):
	"""The encounters the invoice bills: the visit of a billed appointment, the encounter that
	ordered a billed test or exam; else the patient's encounter that day, or the last before it."""
	names = []

	def add(name):
		if name and name not in names:
			names.append(name)

	for item in invoice.get("items") or []:
		dt, dn = item.get("reference_dt"), item.get("reference_dn")
		if not dt or not dn:
			continue
		if dt == "Patient Encounter":
			add(dn)
		elif dt == "Patient Appointment":
			for name in frappe.get_all("Patient Encounter", filters={"appointment": dn, "docstatus": ("<", 2)}, pluck="name"):
				add(name)
		elif frappe.get_meta(dt).has_field("service_request"):
			order = frappe.db.get_value(dt, dn, "service_request")
			if order:
				source, group = frappe.db.get_value("Service Request", order, ["source_doc", "order_group"]) or (None, None)
				if source == "Patient Encounter":
					add(group)
	if names or not invoice.get("patient"):
		return names
	on_day = frappe.get_all(
		"Patient Encounter",
		filters={"patient": invoice.patient, "docstatus": ("<", 2), "encounter_date": getdate(invoice.posting_date)},
		pluck="name",
		order_by="creation asc",
	)
	if on_day:
		return on_day
	return frappe.get_all(
		"Patient Encounter",
		filters={"patient": invoice.patient, "docstatus": ("<", 2), "encounter_date": ("<=", getdate(invoice.posting_date))},
		pluck="name",
		order_by="encounter_date desc, creation desc",
		limit=1,
	)


def claim_details(invoice):
	"""(diagnosis codes, service date, doctor licence, eligibility reference) for an invoice."""
	encounters = visit_encounters(invoice)
	diagnoses = []
	if encounters:
		for diagnosis in frappe.get_all(
			"Patient Encounter Diagnosis",
			filters={"parenttype": "Patient Encounter", "parent": ("in", encounters)},
			pluck="diagnosis",
			order_by="idx",
		):
			diagnoses.append(diagnosis)
	inpatient = invoice.get("inpatient_record")
	if inpatient and frappe.db.exists("Inpatient Record", inpatient):
		diagnoses += frappe.get_all(
			"Patient Encounter Diagnosis",
			filters={"parenttype": "Inpatient Record", "parent": inpatient},
			pluck="diagnosis",
			order_by="idx",
		)
	codes = []
	for diagnosis in diagnoses:
		code = icd_code(diagnosis)
		if code and code not in codes:
			codes.append(code)

	service_date = None
	practitioner = invoice.get("ref_practitioner")
	if encounters:
		first = frappe.db.get_value("Patient Encounter", encounters[0], ["encounter_date", "practitioner"], as_dict=True)
		service_date = first.encounter_date
		practitioner = practitioner or first.practitioner
	if not practitioner:
		practitioner = next((i.get("practitioner") for i in invoice.get("items") or [] if i.get("practitioner")), None)
	licence = frappe.db.get_value("Healthcare Practitioner", practitioner, "shifa_license_number") if practitioner else None
	reference = eligibility_reference(invoice.patient, invoice.posting_date) if invoice.get("patient") else None
	return ", ".join(codes), service_date or getdate(invoice.posting_date), licence, reference


def fill_claim_details(invoice):
	"""Fill the claim fields of a contract invoice that are still empty; the billing office can
	correct them on the invoice, even after it is submitted."""
	codes, service_date, licence, reference = claim_details(invoice)
	for field, value in (
		("shifa_claim_diagnoses", codes),
		("shifa_service_date", service_date),
		("shifa_doctor_license", licence),
		("shifa_eligibility_reference", reference),
	):
		if value and not invoice.get(field):
			invoice.set(field, value)


@frappe.whitelist(methods=["POST"])
def refresh_claim_details(sales_invoice: str) -> dict:
	"""Sales Invoice > Claim Details: fill what is still empty from the visit."""
	invoice = frappe.get_doc("Sales Invoice", sales_invoice)
	invoice.check_permission("write")
	fill_claim_details(invoice)
	values = {f: invoice.get(f) for f in CLAIM_FIELDS}
	frappe.db.set_value("Sales Invoice", invoice.name, values)
	return values


CLAIM_FIELDS = ("shifa_claim_diagnoses", "shifa_service_date", "shifa_doctor_license", "shifa_eligibility_reference")


def split_codes(text):
	return [c.strip().upper() for c in re.split(r"[,;\s]+", text or "") if c.strip()]


# ---------------------------------------------------------------------------------------------
# The claim
# ---------------------------------------------------------------------------------------------


def month_invoices(contract, from_date, to_date, company=None, exclude_claim=None):
	"""The contract's submitted claim invoices of the period that no other Dhamani Claim holds."""
	from shifa.accounts.contracts import CONTRACT_SHARE

	filters = {
		"docstatus": 1,
		"shifa_contract_role": CONTRACT_SHARE,
		"shifa_payer_contract": contract,
		"posting_date": ("between", (getdate(from_date), getdate(to_date))),
		"is_return": 0,
	}
	if company:
		filters["company"] = company
	names = frappe.get_all("Sales Invoice", filters=filters, pluck="name", order_by="posting_date asc, name asc")
	taken = set(
		frappe.get_all(
			"Dhamani Claim Invoice",
			filters={"sales_invoice": ("in", names or [""]), "parent": ("!=", exclude_claim or "")},
			pluck="sales_invoice",
		)
	)
	return [n for n in names if n not in taken]


def invoice_row(name):
	inv = frappe.get_doc("Sales Invoice", name)
	patient = frappe.db.get_value(
		"Patient", inv.patient, ["shifa_dhamani_beneficiary", "patient_name"], as_dict=True
	) or frappe._dict()
	return {
		"sales_invoice": inv.name,
		"posting_date": inv.posting_date,
		"patient": inv.patient,
		"patient_name": inv.patient_name or patient.patient_name,
		"beneficiary_number": patient.shifa_dhamani_beneficiary,
		"approval_number": inv.get("shifa_approval_number"),
		"diagnoses": inv.get("shifa_claim_diagnoses"),
		"amount": flt(inv.grand_total),
		"claim_status": PENDING,
	}


def validation_problems(claim):
	"""What stops the claim from being accepted, one line each, as the Odoo suite checks it, plus
	the pre-approvals the contract requires."""
	problems = []
	if not settings().get("dhamani_provider_code"):
		problems.append(_("The HIA provider code is missing in Shifa Settings."))
	contract = frappe.get_doc("Payer Contract", claim.payer_contract) if claim.payer_contract else None
	from shifa.accounts.contracts import contract_lines

	for row in claim.get("invoices") or []:
		inv = frappe.get_doc("Sales Invoice", row.sales_invoice)
		label = f"{inv.name} / {inv.patient_name or ''}"
		patient = frappe.db.get_value(
			"Patient", inv.patient, ["shifa_dhamani_beneficiary", "shifa_national_id"], as_dict=True
		) or frappe._dict()
		if not patient.shifa_dhamani_beneficiary and not patient.shifa_national_id:
			problems.append(_("{0}: no beneficiary number or national ID").format(label))
		if not split_codes(inv.get("shifa_claim_diagnoses")):
			problems.append(_("{0}: no ICD-10 diagnosis").format(label))
		missing = []
		for item in inv.items:
			if not frappe.get_cached_value("Item", item.item_code, "shifa_hia_service_code"):
				name = item.item_name or item.item_code
				if name not in missing:
					missing.append(name)
		if missing:
			problems.append(_("{0}: no HIA code for {1}").format(label, ", ".join(missing)))
		if contract and not (inv.get("shifa_approval_number") or "").strip():
			_shares, needs_approval = contract_lines(contract, inv)
			if needs_approval:
				problems.append(_("{0}: no approval number for {1}").format(label, ", ".join(needs_approval)))
	return problems


def payload(claim):
	s = settings()
	company_currency = frappe.get_cached_value("Company", claim.company, "default_currency")
	encounters = []
	for row in claim.get("invoices") or []:
		inv = frappe.get_doc("Sales Invoice", row.sales_invoice)
		patient = frappe.db.get_value(
			"Patient",
			inv.patient,
			["patient_name", "sex", "dob", "shifa_dhamani_beneficiary", "shifa_dhamani_card", "shifa_national_id", "shifa_member_id"],
			as_dict=True,
		) or frappe._dict()
		services = []
		for item in inv.items:
			code, tariff = frappe.get_cached_value("Item", item.item_code, ["shifa_hia_service_code", "shifa_hia_tariff"])
			services.append(
				{
					"serviceCode": code or item.item_code,
					"description": item.item_name or item.description,
					"quantity": flt(item.qty),
					"unitPrice": flt(item.rate),
					"tariff": flt(tariff) or None,
					"amount": flt(item.amount),
				}
			)
		encounters.append(
			{
				"invoiceNumber": inv.name,
				"invoiceDate": str(getdate(inv.posting_date)),
				"serviceDate": str(getdate(inv.get("shifa_service_date") or inv.posting_date)),
				"beneficiaryNumber": patient.shifa_dhamani_beneficiary,
				"cardNumber": patient.shifa_dhamani_card,
				"nationalId": patient.shifa_national_id,
				"memberNumber": patient.shifa_member_id,
				"patientName": inv.patient_name or patient.patient_name,
				"gender": {"Male": "male", "Female": "female"}.get(patient.sex, (patient.sex or "").lower() or None),
				"birthDate": str(patient.dob) if patient.dob else None,
				"approvalNumber": inv.get("shifa_approval_number"),
				"eligibilityReference": inv.get("shifa_eligibility_reference"),
				"diagnoses": split_codes(inv.get("shifa_claim_diagnoses")),
				"doctorLicense": inv.get("shifa_doctor_license"),
				"services": services,
				"total": flt(inv.grand_total),
			}
		)
	return {
		"format": CLAIM_FORMAT,
		"providerCode": s.get("dhamani_provider_code"),
		"providerName": claim.company,
		"claimReference": claim.name,
		"periodFrom": str(getdate(claim.from_date)),
		"periodTo": str(getdate(claim.to_date)),
		"currency": company_currency,
		"encounterCount": len(encounters),
		"totalAmount": flt(sum(e["total"] for e in encounters)),
		"encounters": encounters,
	}


XLSX_HEADERS = [
	"Invoice", "Service Date", "Beneficiary No.", "National ID", "Patient", "Gender", "Birth Date",
	"Approval No.", "Diagnoses (ICD-10)", "Doctor Licence", "Service Code", "Description",
	"Qty", "Unit Price", "Amount",
]


def xlsx(data):
	"""The claim as one sheet, a line per service, right to left, as in the Odoo suite."""
	import xlsxwriter

	output = io.BytesIO()
	workbook = xlsxwriter.Workbook(output, {"in_memory": True})
	sheet = workbook.add_worksheet("Claim")
	sheet.right_to_left()
	bold = workbook.add_format({"bold": True, "bg_color": "#DDEBF7", "border": 1})
	money = workbook.add_format({"num_format": "#,##0"})
	sheet.write_row(0, 0, XLSX_HEADERS, bold)
	row = 1
	for enc in data["encounters"]:
		for service in enc["services"]:
			sheet.write_row(
				row,
				0,
				[
					enc["invoiceNumber"], enc["serviceDate"], enc["beneficiaryNumber"] or "", enc["nationalId"] or "",
					enc["patientName"] or "", enc["gender"] or "", enc["birthDate"] or "", enc["approvalNumber"] or "",
					", ".join(enc["diagnoses"]), enc["doctorLicense"] or "", service["serviceCode"] or "",
					service["description"] or "", service["quantity"],
				],
			)
			sheet.write_number(row, 13, service["unitPrice"], money)
			sheet.write_number(row, 14, service["amount"], money)
			row += 1
	sheet.write(row + 1, 13, "Total", bold)
	sheet.write_number(row + 1, 14, data["totalAmount"], money)
	sheet.set_column(0, 14, 16)
	workbook.close()
	return output.getvalue()


def attach(claim, field, filename, content):
	for old in frappe.get_all(
		"File", filters={"attached_to_doctype": claim.doctype, "attached_to_name": claim.name, "attached_to_field": field}, pluck="name"
	):
		frappe.delete_doc("File", old, ignore_permissions=True, force=True)
	file = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": filename,
			"attached_to_doctype": claim.doctype,
			"attached_to_name": claim.name,
			"attached_to_field": field,
			"is_private": 1,
			"content": content,
		}
	).insert(ignore_permissions=True)
	return file.file_url


def make_claim_file(claim):
	if not claim.get("invoices"):
		frappe.throw(_("The claim {0} has no invoices.").format(claim.name))
	data = payload(claim)
	base = (claim.name or "claim").replace("/", "-")
	claim.json_file = attach(claim, "json_file", f"{base}.json", json.dumps(data, ensure_ascii=False, indent=2).encode())
	claim.excel_file = attach(claim, "excel_file", f"{base}.xlsx", xlsx(data))
	return data


def submit_claim(claim):
	problems = validation_problems(claim)
	if problems:
		frappe.throw(_("Fix these problems before submitting:") + "<br>" + "<br>".join(frappe.utils.escape_html(p) for p in problems))
	data = make_claim_file(claim)
	answer = call("POST", path("dhamani_claim_path"), data)
	claim.dhamani_reference = answer.get("reference") or answer.get("claimId") or answer.get("id")
	claim.submitted_on = now_datetime()
	return answer


def fetch_status(claim):
	if not claim.dhamani_reference:
		frappe.throw(_("The claim has no Dhamani reference yet."))
	data = call("GET", path("dhamani_claim_status_path").replace("{reference}", claim.dhamani_reference))
	by_invoice = {item.get("invoiceNumber"): item for item in data.get("encounters") or [] if isinstance(item, dict)}
	for row in claim.invoices:
		if row.claim_status != PENDING:
			continue
		item = by_invoice.get(row.sales_invoice)
		if not item:
			continue
		status = STATUS_MAP.get(str(item.get("status", "")).upper())
		if not status:
			continue
		approved = item.get("approvedAmount")
		if approved is None:
			approved = row.amount if status == APPROVED else 0
		row.claim_status = status
		row.approved_amount = flt(approved)
		row.rejection_reason = item.get("reason") or item.get("rejectionReason")
	return data
