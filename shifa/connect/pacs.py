"""PACS and DICOM for Shifa's imaging orders.

An imaging order in Shifa is Marley's Service Request for an imaging Observation Template (from the
encounter's Imaging Orders table). Each one gets an Accession Number and a DICOM Study Instance UID
when it is made; its exam's Imaging Modality gives the DICOM modality and the AE title.

- Modality Worklist: a JSON feed of the orders waiting for the scanner, in DICOM attribute names,
  for an Orthanc / dcm4chee / Mirth worklist plugin (token).
- HL7: each order is pushed as ORM^O01 to the interface engine's HTTP listener (cancelled ones as CA).
- DICOMweb QIDO-RS: every ten minutes the PACS is asked which waiting orders have images.
- Reports: the RIS posts the radiologist's report (JSON or HL7 ORU^R01); it fills the exam's
  Observation as Preliminary, for the radiologist to approve in Shifa.
- "Open in PACS Viewer" from the order or the Observation, with the viewer address in settings.

The machines are found by token; the order is found by its accession number alone."""

import frappe
import requests
from frappe import _
from frappe.model.naming import getseries
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, get_datetime, getdate, now_datetime, nowdate

from shifa.connect import hl7
from shifa.connect.api_auth import authorized, json_body, raw_body, respond
from shifa.connect.lab_interface import as_system

SETTINGS = "Shifa Settings"
TIMEOUT = 10

SCHEDULED, ARRIVED, ACQUIRED, REPORTED, CANCELLED = (
	"Scheduled",
	"Patient Arrived",
	"Images Acquired",
	"Preliminary Report",
	"Cancelled",
)
WAITING = (SCHEDULED, ARRIVED)
HL7_SENT, HL7_FAILED = "Sent", "Send Failed"
CLOSED_REQUESTS = ("completed-Request Status", "revoked-Request Status", "entered-in-error-Request Status")


def settings():
	return frappe.get_cached_doc(SETTINGS)


def is_imaging_order(doc):
	return (
		doc.get("template_dt") == "Observation Template"
		and doc.get("template_dn")
		and frappe.get_cached_value("Observation Template", doc.template_dn, "observation_category") == "Imaging"
	)


# ---------------------------------------------------------------------------------------------
# Numbers
# ---------------------------------------------------------------------------------------------


def new_accession():
	"""Year and a running number, 9 digits (DICOM allows 16): 260000123."""
	year = nowdate()[2:4]
	return year + getseries(f"SHIFA-ACC-{year}-", 7)


def assign_study_ids(doc, method=None):
	"""Service Request.before_insert: an imaging order gets its accession number and study UID."""
	if not is_imaging_order(doc) or doc.get("shifa_accession_number"):
		return
	doc.shifa_accession_number = new_accession()
	doc.shifa_study_uid = hl7.study_uid(settings().get("dicom_uid_root") or None)
	doc.shifa_imaging_status = SCHEDULED


# ---------------------------------------------------------------------------------------------
# The order as the PACS sees it
# ---------------------------------------------------------------------------------------------


def modality_of(template):
	name = frappe.get_cached_value("Observation Template", template, "shifa_imaging_modality")
	if not name:
		return frappe._dict()
	return frappe._dict(
		frappe.db.get_value("Imaging Modality", name, ["name", "modality", "ae_title", "station_name"], as_dict=True) or {}
	)


def patient_of(order):
	return frappe._dict(
		frappe.db.get_value(
			"Patient", order.patient, ["name", "patient_name", "shifa_file_number", "dob", "sex", "mobile"], as_dict=True
		)
		or {}
	)


def priority_of(order):
	if order.get("emergency_record"):
		return "stat"
	code = (order.get("priority") or "").lower()
	return "stat" if "stat" in code else ("urgent" if "urgent" in code or "asap" in code else "routine")


def scheduled_of(order):
	if order.get("occurrence_date"):
		return get_datetime(f"{order.occurrence_date} {order.get('occurrence_time') or '00:00:00'}")
	return get_datetime(order.creation)


def worklist_item(order):
	"""A Modality Worklist entry in DICOM attribute keywords (the Odoo suite's)."""
	patient = patient_of(order)
	modality = modality_of(order.template_dn)
	start = scheduled_of(order)
	return {
		"AccessionNumber": order.shifa_accession_number,
		"StudyInstanceUID": order.shifa_study_uid,
		"PatientID": patient.shifa_file_number or patient.name,
		"PatientName": hl7.person_name(patient.patient_name),
		"PatientBirthDate": getdate(patient.dob).strftime("%Y%m%d") if patient.dob else "",
		"PatientSex": hl7.sex_code(patient.sex),
		"Modality": modality.modality or "OT",
		"ScheduledStationAETitle": modality.ae_title or "",
		"ScheduledStationName": modality.station_name or "",
		"ScheduledProcedureStepStartDate": start.strftime("%Y%m%d"),
		"ScheduledProcedureStepStartTime": start.strftime("%H%M%S"),
		"ScheduledProcedureStepDescription": order.template_dn,
		"RequestedProcedureID": order.shifa_accession_number,
		"RequestedProcedureDescription": order.template_dn,
		"RequestedProcedurePriority": {"stat": "STAT", "urgent": "HIGH"}.get(priority_of(order), "ROUTINE"),
		"ReferringPhysicianName": hl7.person_name(order.get("practitioner_name") or ""),
		"ReasonForTheRequestedProcedure": order.get("order_description") or order.get("patient_instructions") or "",
	}


def orm_message(order, control="NW"):
	patient = patient_of(order)
	modality = modality_of(order.template_dn)
	return hl7.build_orm(
		{
			"accession": order.shifa_accession_number,
			"study_uid": order.shifa_study_uid,
			"order_id": order.name,
			"patient_id": patient.shifa_file_number or patient.name,
			"patient_name": patient.patient_name,
			"birth_date": getdate(patient.dob) if patient.dob else None,
			"sex": patient.sex,
			"phone": patient.mobile,
			"inpatient": bool(order.get("inpatient_record")),
			"doctor_id": order.get("practitioner"),
			"doctor_name": order.get("practitioner_name"),
			"scheduled": scheduled_of(order),
			"priority": priority_of(order),
			"exam_code": frappe.get_cached_value("Observation Template", order.template_dn, "abbr") or order.template_dn,
			"exam_name": order.template_dn,
			"modality": modality.modality or "OT",
			"clinical_info": order.get("order_description"),
			"facility": settings().get("hl7_sending_facility") or "HOSPITAL",
		},
		control=control,
	)


# ---------------------------------------------------------------------------------------------
# HL7 push
# ---------------------------------------------------------------------------------------------


def send_order(name, control="NW"):
	"""Push one order to the interface engine; the result is kept on the order."""
	url = settings().get("hl7_order_url")
	if not url:
		return
	order = frappe.get_doc("Service Request", name)
	try:
		response = requests.post(
			url, data=orm_message(order, control).encode("utf-8"), headers={"Content-Type": "application/hl7-v2; charset=utf-8"}, timeout=TIMEOUT
		)
		response.raise_for_status()
		frappe.db.set_value("Service Request", name, {"shifa_hl7_status": HL7_SENT, "shifa_hl7_error": None}, update_modified=False)
	except requests.exceptions.RequestException as e:
		frappe.db.set_value(
			"Service Request", name, {"shifa_hl7_status": HL7_FAILED, "shifa_hl7_error": str(e)[:250]}, update_modified=False
		)


def order_submitted(doc, method=None):
	"""Service Request.on_submit: the imaging order goes to the RIS once the request is committed."""
	if is_imaging_order(doc) and doc.get("shifa_accession_number") and settings().get("hl7_order_url"):
		frappe.enqueue(send_order, name=doc.name, enqueue_after_commit=True, now=frappe.flags.in_test)


def order_cancelled(doc, method=None):
	if not is_imaging_order(doc) or not doc.get("shifa_accession_number"):
		return
	frappe.db.set_value("Service Request", doc.name, "shifa_imaging_status", CANCELLED, update_modified=False)
	if settings().get("hl7_order_url"):
		frappe.enqueue(send_order, name=doc.name, control="CA", enqueue_after_commit=True, now=frappe.flags.in_test)


def resend_failed_orders():
	"""Every ten minutes: orders the interface engine did not receive are sent again."""
	if not settings().get("hl7_order_url"):
		return
	for name in frappe.get_all(
		"Service Request",
		filters={"shifa_hl7_status": HL7_FAILED, "shifa_imaging_status": ("in", WAITING), "docstatus": 1},
		pluck="name",
		limit=100,
	):
		send_order(name)


@frappe.whitelist(methods=["POST"])
def resend_order(service_request: str) -> str:
	frappe.has_permission("Service Request", "write", doc=service_request, throw=True)
	if not settings().get("hl7_order_url"):
		frappe.throw(_("Enter the HL7 Order Endpoint in Shifa Settings first."))
	send_order(service_request)
	return frappe.db.get_value("Service Request", service_request, "shifa_hl7_status")


# ---------------------------------------------------------------------------------------------
# Study events and QIDO-RS
# ---------------------------------------------------------------------------------------------


def mark(name, status, study_uid=None, image_count=None):
	values = {"shifa_imaging_status": status}
	if study_uid:
		values["shifa_study_uid"] = study_uid
	if image_count is not None:
		values["shifa_image_count"] = cint(image_count)
	frappe.db.set_value("Service Request", name, values, update_modified=False)


@frappe.whitelist(methods=["POST"])
def patient_arrived(service_request: str) -> None:
	"""Service Request > Patient Arrived (radiology reception)."""
	frappe.has_permission("Service Request", "write", doc=service_request, throw=True)
	if frappe.db.get_value("Service Request", service_request, "shifa_imaging_status") == SCHEDULED:
		mark(service_request, ARRIVED)


def sync_from_pacs():
	"""Every ten minutes: ask the PACS (DICOMweb QIDO-RS) which waiting orders have images."""
	s = settings()
	if not s.get("dicomweb_url"):
		return
	names = frappe.get_all(
		"Service Request",
		filters={"shifa_imaging_status": ("in", WAITING), "docstatus": 1, "shifa_accession_number": ("is", "set")},
		pluck="name",
		order_by="creation desc",
		limit=200,
	)
	query_pacs(names)


def query_pacs(names):
	s = settings()
	base = s.dicomweb_url.rstrip("/")
	auth = None
	if s.get("dicomweb_user"):
		auth = (s.dicomweb_user, s.get_password("dicomweb_password", raise_exception=False) or "")
	found = 0
	for name in names:
		accession = frappe.db.get_value("Service Request", name, "shifa_accession_number")
		try:
			response = requests.get(
				f"{base}/studies",
				params={"AccessionNumber": accession, "includefield": "00201208"},
				headers={"Accept": "application/dicom+json"},
				auth=auth,
				timeout=TIMEOUT,
			)
			if response.status_code == 204:
				continue
			response.raise_for_status()
			results = response.json() or []
		except (requests.exceptions.RequestException, ValueError) as e:
			frappe.logger("shifa").warning(f"QIDO-RS query failed for {accession}: {e}")
			continue
		if not results:
			continue
		dataset = results[0]
		uid = (dataset.get("0020000D", {}).get("Value") or [None])[0]
		count = (dataset.get("00201208", {}).get("Value") or [0])[0]
		mark(name, ACQUIRED, study_uid=uid, image_count=count or 0)
		found += 1
	return found


# ---------------------------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------------------------


def order_by_accession(accession):
	accession = (accession or "").strip()
	if not accession:
		return None
	return frappe.db.get_value("Service Request", {"shifa_accession_number": accession, "docstatus": 1}, "name")


def observation_for(order_name):
	"""The exam's Observation: the one already made for the order, else made now as Marley makes it."""
	existing = frappe.db.get_value(
		"Observation", {"service_request": order_name, "docstatus": ("<", 2)}, "name", order_by="creation desc"
	)
	if existing:
		return frappe.get_doc("Observation", existing)
	from healthcare.healthcare.doctype.service_request.service_request import make_observation

	result = make_observation(order_name)
	if result and result[1] == "Observation":
		return frappe.get_doc("Observation", result[0])
	return None


def apply_report(order_name, findings=None, impression=None, radiologist=None, critical=False):
	"""Fill the exam's Observation as a Preliminary report. An approved (submitted) one is left
	as it is: the radiologist changes it in Shifa by amending it."""
	observation = observation_for(order_name)
	if not observation:
		frappe.throw(_("The Observation of imaging order {0} could not be made.").format(order_name))
	if observation.docstatus == 1:
		return observation, False
	if findings:
		observation.result = findings
	if impression:
		observation.result_interpretation = impression
	notes = []
	if radiologist:
		notes.append(_("Reported by {0} (from the PACS)").format(radiologist))
	if critical:
		notes.insert(0, _("Critical finding"))
	if notes:
		observation.note = "<p>" + "</p><p>".join(frappe.utils.escape_html(n) for n in notes) + "</p>"
	observation.flags.ignore_permissions = True
	observation.save()
	mark(order_name, REPORTED)
	if critical:
		notify_critical(order_name, observation)
	return observation, True


def notify_critical(order_name, observation):
	practitioner = frappe.db.get_value("Service Request", order_name, "practitioner")
	user = practitioner and frappe.db.get_value("Healthcare Practitioner", practitioner, "user_id")
	if not user:
		return
	frappe.get_doc(
		{
			"doctype": "Notification Log",
			"for_user": user,
			"type": "Alert",
			"document_type": "Observation",
			"document_name": observation.name,
			"subject": _("Critical imaging finding: {0} for {1}").format(observation.observation_template, observation.patient_name),
		}
	).insert(ignore_permissions=True)


# ---------------------------------------------------------------------------------------------
# Viewer
# ---------------------------------------------------------------------------------------------


@frappe.whitelist()
def viewer_url(service_request: str) -> str | None:
	"""The PACS viewer's address of an order whose images are in the PACS."""
	frappe.has_permission("Service Request", "read", doc=service_request, throw=True)
	template = settings().get("pacs_viewer_url")
	if not template:
		frappe.throw(_("Enter the PACS Viewer URL in Shifa Settings first."))
	order = frappe.db.get_value(
		"Service Request", service_request, ["shifa_study_uid", "shifa_accession_number", "patient"], as_dict=True
	)
	if not order or not order.shifa_study_uid:
		frappe.throw(_("This order has no DICOM study."))
	file_number = frappe.db.get_value("Patient", order.patient, "shifa_file_number") or order.patient
	from urllib.parse import quote

	return (
		template.replace("{study_uid}", quote(order.shifa_study_uid))
		.replace("{accession}", quote(order.shifa_accession_number or ""))
		.replace("{patient_id}", quote(file_number))
	)


# ---------------------------------------------------------------------------------------------
# Endpoints for the PACS / interface engine
# ---------------------------------------------------------------------------------------------


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=1200, seconds=60 * 60)
def worklist(modality: str | None = None, ae_title: str | None = None, date: str | None = None):
	"""GET /api/method/shifa.connect.pacs.worklist?modality=CT&ae_title=CT01&date=20261215
	Authorization: Bearer <Radiology API Token>. The orders waiting for the scanner; an order still
	waiting for the cashier is left out."""
	if not authorized("radiology"):
		return respond({"error": "unauthorized"}, 401)
	from shifa.laboratory.orders import waits_for_payment

	with as_system():
		orders = frappe.get_all(
			"Service Request",
			filters={
				"docstatus": 1,
				"shifa_imaging_status": ("in", WAITING),
				"shifa_accession_number": ("is", "set"),
				"status": ("not in", CLOSED_REQUESTS),
			},
			fields=[
				"name", "creation", "patient", "template_dn", "practitioner", "practitioner_name", "priority",
				"emergency_record", "inpatient_record", "billing_status", "occurrence_date", "occurrence_time",
				"order_description", "patient_instructions", "shifa_accession_number", "shifa_study_uid",
			],
			order_by="creation asc",
			limit=500,
		)
		items = []
		for order in orders:
			if waits_for_payment(order):
				continue
			item = worklist_item(order)
			if modality and item["Modality"] != modality.upper():
				continue
			if ae_title and item["ScheduledStationAETitle"] != ae_title:
				continue
			if date and item["ScheduledProcedureStepStartDate"] != date.replace("-", ""):
				continue
			items.append(item)
		return respond(items)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=1200, seconds=60 * 60)
def study_event():
	"""JSON {"accession", "event": "arrived" | "acquired", "study_uid", "image_count"}."""
	if not authorized("radiology"):
		return respond({"error": "unauthorized"}, 401)
	data = json_body()
	if not isinstance(data, dict):
		return respond({"error": "invalid json"}, 400)
	with as_system():
		name = order_by_accession(data.get("accession"))
		if not name:
			return respond({"error": "study not found"}, 404)
		if data.get("event") == "arrived":
			mark(name, ARRIVED, study_uid=data.get("study_uid"))
		elif data.get("event") == "acquired":
			mark(name, ACQUIRED, study_uid=data.get("study_uid"), image_count=data.get("image_count") or 0)
		else:
			return respond({"error": "unknown event"}, 400)
		return respond({"accession": data.get("accession"), "state": frappe.db.get_value("Service Request", name, "shifa_imaging_status")})


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=1200, seconds=60 * 60)
def report():
	"""The radiologist's report from the RIS: JSON {"accession", "findings", "impression",
	"radiologist", "critical"} or a raw HL7 ORU^R01 message. Filled as a Preliminary report."""
	if not authorized("radiology"):
		return respond({"error": "unauthorized"}, 401)
	body = raw_body()
	content_type = (frappe.get_request_header("Content-Type") or "").lower()
	if "json" in content_type or body.lstrip().startswith("{"):
		data = json_body()
		if not isinstance(data, dict):
			return respond({"error": "invalid json"}, 400)
		is_hl7 = False
	else:
		data = hl7.parse_oru_report(body)
		is_hl7 = True
	with as_system():
		name = order_by_accession(data.get("accession"))
		if not name:
			return respond({"error": "study not found"}, 404)
		try:
			observation, applied = apply_report(
				name,
				findings=data.get("findings"),
				impression=data.get("impression"),
				radiologist=data.get("radiologist"),
				critical=bool(data.get("critical")),
			)
		except frappe.ValidationError as e:
			frappe.db.rollback()
			frappe.clear_messages()
			return respond({"error": str(e) or "not accepted"}, 409)
		result = {"accession": data.get("accession"), "observation": observation.name, "state": observation.status, "applied": applied}
		if is_hl7:
			from shifa.connect.lab_protocols import hl7_ack

			result["ack"] = hl7_ack(body, "AA")
		return respond(result)
