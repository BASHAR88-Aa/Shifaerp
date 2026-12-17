"""Patient wristbands, sample labels, and finding a patient from a scanned barcode.

A wristband carries the patient's file number as a Code 128 barcode (patient IDs can be Arabic
names, which a barcode cannot hold). Any screen can then take a scan from a
USB scanner (it types like a keyboard) and open that patient's card: admission, lab tests,
imaging, medicines and unpaid invoices. A sample label carries the sample's own number, so the
lab can open the test for a tube by scanning it.
"""

import base64

import frappe
from frappe import _
from frappe.utils import date_diff, format_datetime, getdate, nowdate

WRISTBAND_FORMAT = "Shifa Wristband"
SAMPLE_LABEL_FORMAT = "Shifa Sample Label"

ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

# What a scanned code can be, in the order it is tried. Each gives the patient through this field.
SCANNABLE = [
	("Patient", "name"),
	("Sample Collection", "patient"),
	("Lab Test", "patient"),
	("Specimen", "patient"),
	("Inpatient Record", "patient"),
	("Emergency Record", "patient"),
	("Observation", "patient"),
	("Service Request", "patient"),
	("Patient Encounter", "patient"),
]

ACTIVE_EMERGENCY = ("Registered", "Triaged", "In Treatment", "Awaiting Disposition")
IMAGING_DONE = ("Final", "Amended", "Corrected", "Cancelled", "Entered in Error")
CLOSED_REQUESTS = ("completed-Request Status", "revoked-Request Status", "entered-in-error-Request Status")


def normalize(code):
	"""A scanned or typed code, with Arabic digits made Latin and spaces trimmed."""
	return (code or "").translate(ARABIC_DIGITS).strip()


def barcode_svg(value, height=24):
	"""A Code 128 barcode as an SVG data URI that stretches to whatever box the print format gives it."""
	from barcode import Code128

	modules = Code128(str(value)).build()[0]
	quiet = 10
	bars = []
	x = 0
	while x < len(modules):
		if modules[x] == "1":
			start = x
			while x < len(modules) and modules[x] == "1":
				x += 1
			bars.append(f'<rect x="{start + quiet}" y="0" width="{x - start}" height="{height}"/>')
		else:
			x += 1
	svg = (
		f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {len(modules) + 2 * quiet} {height}" '
		f'preserveAspectRatio="none" shape-rendering="crispEdges">'
		f'<rect width="100%" height="100%" fill="#fff"/><g fill="#000">{"".join(bars)}</g></svg>'
	)
	return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def qr_svg(value, scale=4):
	"""A QR code as an SVG data URI, with pyqrcode (Frappe's own dependency for two-factor login)."""
	from io import BytesIO

	from pyqrcode import create

	stream = BytesIO()
	create(str(value), error="M").svg(stream, scale=scale, background="#fff", module_color="#000", xmldecl=False)
	return "data:image/svg+xml;base64," + base64.b64encode(stream.getvalue()).decode()


def age_text(dob, on=None):
	"""Age as staff say it: years for adults and children, months for babies, days for newborns."""
	if not dob:
		return ""
	days = date_diff(on or nowdate(), getdate(dob))
	if days < 0:
		return ""
	if days < 31:
		return _("{0} days").format(days)
	if days < 365 * 2:
		return _("{0} months").format(days * 12 // 365)
	return _("{0} years").format(days // 365)


def current_bed(inpatient_record):
	"""(ward, bed) the patient is in now for this admission, or (None, None)."""
	if not inpatient_record:
		return None, None
	beds = frappe.get_all(
		"Inpatient Occupancy",
		filters={"parent": inpatient_record, "parenttype": "Inpatient Record", "left": 0},
		fields=["service_unit"],
		order_by="check_in desc",
		limit=1,
	)
	if not beds or not beds[0].service_unit:
		return None, None
	unit = frappe.db.get_value(
		"Healthcare Service Unit", beds[0].service_unit, ["healthcare_service_unit_name", "parent_healthcare_service_unit"], as_dict=True
	)
	if not unit:
		return None, beds[0].service_unit
	ward = unit.parent_healthcare_service_unit
	if ward:
		ward = frappe.db.get_value("Healthcare Service Unit", ward, "healthcare_service_unit_name") or ward
	bed = unit.healthcare_service_unit_name or ""
	# Beds made with the ward are named "<ward> - Bed 3"; the band already shows the ward.
	if ward and bed.startswith(ward + " - "):
		bed = bed[len(ward) + 3 :]
	return ward, bed


def wristband(patient):
	"""Everything the wristband print format shows, for one patient."""
	p = frappe.db.get_value(
		"Patient",
		patient,
		["name", "patient_name", "sex", "dob", "blood_group", "allergies", "inpatient_record", "inpatient_status"],
		as_dict=True,
	)
	if not p:
		return frappe._dict()
	meta = frappe.get_meta("Patient")
	national_id = frappe.db.get_value("Patient", patient, "shifa_national_id") if meta.has_field("shifa_national_id") else None
	file_number = frappe.db.get_value("Patient", patient, "shifa_file_number") if meta.has_field("shifa_file_number") else None
	code = file_number or (p.name if p.name.isascii() else None)
	admission = frappe._dict()
	if p.inpatient_record and p.inpatient_status in ("Admitted", "Discharge Scheduled", "Admission Scheduled"):
		admission = frappe.db.get_value(
			"Inpatient Record", p.inpatient_record, ["name", "admitted_datetime", "primary_practitioner"], as_dict=True
		) or frappe._dict()
		admission.ward, admission.bed = current_bed(p.inpatient_record)
		if admission.primary_practitioner:
			admission.practitioner_name = frappe.db.get_value(
				"Healthcare Practitioner", admission.primary_practitioner, "practitioner_name"
			)
	return frappe._dict(
		patient=p.name,
		file_number=file_number,
		code=code,
		patient_name=p.patient_name,
		sex=_(p.sex) if p.sex else "",
		dob=frappe.format(p.dob, {"fieldtype": "Date"}) if p.dob else "",
		age=age_text(p.dob),
		blood_group=_(p.blood_group) if p.blood_group else "",
		allergies=allergy_text(p.name, p.allergies),
		national_id=national_id,
		admission=admission,
		admitted_on=format_datetime(admission.admitted_datetime, "dd-MM-yyyy") if admission.get("admitted_datetime") else "",
		barcode=barcode_svg(code) if code else None,
	)


def allergy_text(patient, free_text=None):
	"""Active allergies recorded on the patient (Patient Allergy) plus the free-text note."""
	names = []
	if frappe.db.exists("DocType", "Patient Allergy"):
		names = frappe.get_all(
			"Patient Allergy",
			filters={"patient": patient, "status": "Active"},
			pluck="allergy",
			order_by="severity asc",
			ignore_permissions=True,
		)
	free_text = (free_text or "").strip()
	if free_text and free_text not in names:
		names.append(free_text)
	return "، ".join(n for n in names if n)


def sample_label(sample_collection):
	"""Everything the sample label shows: the sample's barcode, the patient and the tests it is for."""
	s = frappe.db.get_value(
		"Sample Collection",
		sample_collection,
		["name", "patient", "patient_name", "patient_sex", "sample", "collected_time", "inpatient_record", "emergency_record"],
		as_dict=True,
	)
	if not s:
		return frappe._dict()
	dob, file_number = frappe.db.get_value("Patient", s.patient, ["dob", "shifa_file_number"]) if s.patient else (None, None)
	tests = frappe.get_all(
		"Lab Test", filters={"sample": s.name, "docstatus": ("<", 2)}, pluck="lab_test_name", order_by="creation"
	)
	source = "ER" if s.emergency_record else ("IP" if s.inpatient_record else "OP")
	return frappe._dict(
		sample=s.name,
		patient=s.patient,
		file_number=file_number,
		patient_name=s.patient_name,
		sex=_(s.patient_sex) if s.patient_sex else "",
		age=age_text(dob),
		sample_type=_(s.sample) if s.sample else "",
		collected=format_datetime(s.collected_time, "dd-MM HH:mm") if s.collected_time else "",
		tests=", ".join(t for t in tests if t),
		source=source,
		barcode=barcode_svg(s.name),
	)


def find(code):
	"""(doctype, name, patient) for a scanned code, or None. Only records the user may read count."""
	code = normalize(code)
	if not code:
		return None
	# A wristband: the patient's file number. Typed by hand, the leading zeros may be left out.
	if code.isdigit() and frappe.get_meta("Patient").has_field("shifa_file_number"):
		for number in dict.fromkeys([code, code.zfill(6)]):
			name = frappe.db.get_value("Patient", {"shifa_file_number": number}, "name")
			if name and frappe.has_permission("Patient", "read", name):
				return "Patient", name, name
	for doctype, patient_field in SCANNABLE:
		if not frappe.db.exists("DocType", doctype):
			continue
		name = frappe.db.get_value(doctype, code, "name")
		if not name or not frappe.has_permission(doctype, "read", name):
			continue
		patient = name if doctype == "Patient" else frappe.db.get_value(doctype, name, patient_field)
		return doctype, name, patient
	# A typed national ID card number also finds the patient.
	if frappe.get_meta("Patient").has_field("shifa_national_id") and code.isdigit():
		name = frappe.db.get_value("Patient", {"shifa_national_id": code}, "name")
		if name and frappe.has_permission("Patient", "read", name):
			return "Patient", name, name
	return None


@frappe.whitelist()
def scan(code):
	"""What a scan opens. A wristband opens the patient's card. A sample label opens its lab test."""
	found = find(code)
	if not found:
		frappe.throw(_("No patient or sample found for barcode {0}").format(frappe.bold(normalize(code))), title=_("Not Found"))
	doctype, name, patient = found
	result = {"doctype": doctype, "name": name, "patient": patient}
	if doctype == "Sample Collection":
		tests = frappe.get_list("Lab Test", filters={"sample": name, "docstatus": ("<", 2)}, pluck="name")
		if len(tests) == 1:
			result["open"] = {"doctype": "Lab Test", "name": tests[0]}
		elif tests:
			result["open"] = {"doctype": "Lab Test", "filters": {"sample": name}}
		else:
			result["open"] = {"doctype": doctype, "name": name}
	elif doctype in ("Lab Test", "Specimen", "Observation"):
		result["open"] = {"doctype": doctype, "name": name}
	if patient and "open" not in result:
		result["card"] = patient_card(patient)
	return result


def _list(doctype, filters, fields, order_by="creation desc", limit=8):
	if not frappe.db.exists("DocType", doctype) or not frappe.has_permission(doctype, "read"):
		return None
	return frappe.get_list(doctype, filters=filters, fields=["name", *fields], order_by=order_by, limit=limit)


def _item(doctype, row, title, subtitle="", status="", color="gray"):
	return {"doctype": doctype, "name": row.name, "title": title, "subtitle": subtitle, "status": status, "color": color}


@frappe.whitelist()
def patient_card(patient):
	"""The patient's electronic chart at a glance, limited to what the user may see."""
	frappe.has_permission("Patient", "read", patient, throw=True)
	band = wristband(patient)
	band.pop("barcode", None)
	sections = {}

	emergency = _list("Emergency Record", {"patient": patient, "status": ("in", ACTIVE_EMERGENCY)}, ["status", "arrival_datetime"])
	if emergency is not None:
		sections["emergency"] = [
			_item("Emergency Record", r, r.name, format_datetime(r.arrival_datetime, "dd-MM HH:mm"), _(r.status), "red")
			for r in emergency
		]

	samples = _list("Sample Collection", {"patient": patient, "docstatus": 0}, ["sample", "creation"])
	tests = _list(
		"Lab Test",
		{"patient": patient, "docstatus": ("<", 2), "status": ("!=", "Cancelled")},
		["lab_test_name", "status", "creation", "docstatus"],
	)
	if samples is not None or tests is not None:
		lab_colors = {"Draft": "orange", "Completed": "blue", "Approved": "green", "Rejected": "red"}
		sections["lab"] = [
			_item("Sample Collection", r, _("Sample to collect: {0}").format(_(r.sample) if r.sample else r.name), r.name, _("Pending"), "orange")
			for r in samples or []
		] + [
			_item("Lab Test", r, r.lab_test_name or r.name, format_datetime(r.creation, "dd-MM HH:mm"), _(r.status), lab_colors.get(r.status, "gray"))
			for r in tests or []
		]

	imaging_templates = frappe.get_all("Observation Template", filters={"observation_category": "Imaging"}, pluck="name")
	if imaging_templates:
		observations = _list(
			"Observation",
			{"patient": patient, "observation_template": ("in", imaging_templates), "docstatus": ("<", 2)},
			["observation_template", "status", "creation", "service_request"],
		)
		requests = _list(
			"Service Request",
			{"patient": patient, "template_dt": "Observation Template", "template_dn": ("in", imaging_templates), "docstatus": 1, "status": ("not in", CLOSED_REQUESTS)},
			["template_dn", "creation"],
		)
		if observations is not None or requests is not None:
			started = {o.service_request for o in observations or []}
			sections["imaging"] = [
				_item("Service Request", r, _(r.template_dn), format_datetime(r.creation, "dd-MM HH:mm"), _("Ordered"), "orange")
				for r in requests or []
				if r.name not in started
			] + [
				_item(
					"Observation", r, _(r.observation_template), format_datetime(r.creation, "dd-MM HH:mm"), _(r.status),
					"green" if r.status in IMAGING_DONE else "blue",
				)
				for r in observations or []
			]

	medicines = _list("Medication Request", {"patient": patient, "docstatus": 1}, ["medication", "status", "creation"])
	if medicines is not None:
		sections["medication"] = [
			_item("Medication Request", r, _(r.medication) if r.medication else r.name, format_datetime(r.creation, "dd-MM HH:mm"), _((r.status or "").split("-")[0].title()))
			for r in medicines
		]

	encounters = _list("Patient Encounter", {"patient": patient, "docstatus": ("<", 2)}, ["practitioner_name", "encounter_date"], limit=5)
	if encounters is not None:
		sections["encounters"] = [
			_item("Patient Encounter", r, r.practitioner_name or r.name, frappe.format(r.encounter_date, {"fieldtype": "Date"}))
			for r in encounters
		]

	invoices = _list(
		"Sales Invoice", {"patient": patient, "docstatus": 1, "outstanding_amount": (">", 0)}, ["outstanding_amount", "currency", "posting_date"]
	)
	if invoices is not None:
		sections["invoices"] = [
			_item(
				"Sales Invoice", r, frappe.format(r.outstanding_amount, {"fieldtype": "Currency", "options": "currency"}, r),
				frappe.format(r.posting_date, {"fieldtype": "Date"}), _("Unpaid"), "red",
			)
			for r in invoices
		]

	return {"patient": band, "sections": sections}


# Names the print formats call these by (Jinja methods are registered under their function names).
def shifa_wristband(patient):
	return wristband(patient)


def shifa_sample_label(sample_collection):
	return sample_label(sample_collection)


def shifa_barcode(value):
	return barcode_svg(value)
