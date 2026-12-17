"""Imaging exams waiting for the radiology department: ordered but not done, or done but not reported."""

import frappe
from frappe import _
from frappe.utils import flt, get_datetime, now_datetime, time_diff_in_seconds

from shifa.laboratory.orders import waits_for_payment

DONE = ("Final", "Amended", "Corrected", "Cancelled", "Entered in Error")
CLOSED_REQUESTS = ("completed-Request Status", "revoked-Request Status", "entered-in-error-Request Status")


def execute(filters=None):
	filters = frappe._dict(filters or {})
	rows = get_rows(filters)
	return columns(), rows, None, None, summary(rows)


def columns():
	return [
		{"fieldname": "ordered_at", "label": _("Ordered"), "fieldtype": "Datetime", "width": 150},
		{"fieldname": "patient_name", "label": _("Patient Name"), "fieldtype": "Data", "width": 160},
		{"fieldname": "exam", "label": _("Exam"), "fieldtype": "Link", "options": "Observation Template", "width": 150},
		{"fieldname": "source", "label": _("Source"), "fieldtype": "Data", "width": 100},
		{"fieldname": "practitioner_name", "label": _("Requesting Practitioner"), "fieldtype": "Data", "width": 150},
		{"fieldname": "stage", "label": _("Stage"), "fieldtype": "Data", "width": 130},
		{"fieldname": "waiting_hours", "label": _("Waiting Hours"), "fieldtype": "Float", "precision": 1, "width": 110},
		{"fieldname": "service_request", "label": _("Service Request"), "fieldtype": "Link", "options": "Service Request", "width": 130},
		{"fieldname": "accession", "label": _("Accession Number"), "fieldtype": "Data", "width": 110},
		{"fieldname": "imaging_status", "label": _("Imaging Status"), "fieldtype": "Data", "width": 120},
		{"fieldname": "observation", "label": _("Observation"), "fieldtype": "Link", "options": "Observation", "width": 140},
	]


def imaging_templates():
	return frappe.get_all("Observation Template", filters={"observation_category": "Imaging"}, pluck="name")


def get_rows(filters):
	templates = imaging_templates()
	if not templates:
		return []
	company = filters.get("company")
	now = now_datetime()
	rows = []

	observation_filters = {"observation_template": ("in", templates), "status": ("not in", DONE), "docstatus": ("<", 2)}
	if company:
		observation_filters["company"] = company
	observations = frappe.get_all(
		"Observation",
		filters=observation_filters,
		fields=[
			"name", "creation", "patient_name", "observation_template", "practitioner_name", "status",
			"service_request", "emergency_record", "inpatient_record", "result",
		],
	)
	in_progress = set()
	for obs in observations:
		in_progress.add(obs.service_request)
		rows.append(
			_row(
				obs.creation, obs.patient_name, obs.observation_template, obs.emergency_record, obs.inpatient_record,
				obs.practitioner_name, _("Awaiting Report") if obs.result else _("Awaiting Exam"), now,
				service_request=obs.service_request, observation=obs.name,
			)
		)

	request_filters = {
		"template_dt": "Observation Template",
		"template_dn": ("in", templates),
		"docstatus": 1,
		"status": ("not in", CLOSED_REQUESTS),
	}
	if company:
		request_filters["company"] = company
	requests = frappe.get_all(
		"Service Request",
		filters=request_filters,
		fields=[
			"name", "creation", "patient_name", "template_dn", "practitioner_name", "emergency_record",
			"inpatient_record", "billing_status",
		],
	)
	started = set(
		frappe.get_all(
			"Observation",
			filters={"service_request": ("in", [r.name for r in requests] or [""]), "docstatus": ("<", 2)},
			pluck="service_request",
		)
	)
	for req in requests:
		if req.name in started or req.name in in_progress:
			continue
		rows.append(
			_row(
				req.creation, req.patient_name, req.template_dn, req.emergency_record, req.inpatient_record,
				req.practitioner_name, _("Awaiting Payment") if waits_for_payment(req) else _("Ordered"), now,
				service_request=req.name,
			)
		)

	# The PACS side of each order (shifa.connect.pacs): its accession number and where the images are.
	if frappe.get_meta("Service Request").has_field("shifa_accession_number"):
		pacs = {
			r.name: r
			for r in frappe.get_all(
				"Service Request",
				filters={"name": ("in", [r.service_request for r in rows if r.get("service_request")] or [""])},
				fields=["name", "shifa_accession_number", "shifa_imaging_status"],
			)
		}
		for row in rows:
			order = pacs.get(row.get("service_request"))
			if order:
				row.accession = order.shifa_accession_number
				row.imaging_status = _(order.shifa_imaging_status) if order.shifa_imaging_status else None

	# Emergency first, then inpatients, then the longest wait.
	priority = {_("Emergency"): 0, _("Inpatient"): 1, _("Outpatient"): 2}
	rows.sort(key=lambda r: (priority[r.source], -r.waiting_hours))
	if filters.get("source"):
		rows = [r for r in rows if r.source == _(filters.source)]
	return rows


def _row(ordered_at, patient_name, exam, emergency_record, inpatient_record, practitioner_name, stage, now, **links):
	source = _("Emergency") if emergency_record else (_("Inpatient") if inpatient_record else _("Outpatient"))
	return frappe._dict(
		ordered_at=ordered_at,
		patient_name=patient_name,
		exam=exam,
		source=source,
		practitioner_name=practitioner_name,
		stage=stage,
		waiting_hours=flt(time_diff_in_seconds(now, get_datetime(ordered_at)) / 3600, 1),
		**links,
	)


def summary(rows):
	return [
		{"label": _("Waiting"), "value": len(rows), "datatype": "Int"},
		{"label": _("From Emergency"), "value": len([r for r in rows if r.source == _("Emergency")]), "datatype": "Int", "indicator": "Red"},
		{"label": _("Awaiting Report"), "value": len([r for r in rows if r.stage == _("Awaiting Report")]), "datatype": "Int", "indicator": "Orange"},
	]
