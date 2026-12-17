"""Downtime census: every admitted patient with the bed, diagnosis, allergies and the medicines
still to give, printed for each ward so care goes on when the power or the network is down. The
nurses tick the doses given on the paper and enter them when the system is back."""

import frappe
from frappe import _
from frappe.utils import cint, flt, format_time, getdate, nowdate


def execute(filters=None):
	filters = frappe._dict(filters or {})
	rows = get_rows(filters)
	return columns(), rows, None, None, [{"label": _("Patients"), "value": len(rows), "datatype": "Int"}]


def columns():
	return [
		{"fieldname": "ward", "label": _("Ward"), "fieldtype": "Data", "width": 130},
		{"fieldname": "bed", "label": _("Bed"), "fieldtype": "Data", "width": 120},
		{"fieldname": "patient_name", "label": _("Patient Name"), "fieldtype": "Data", "width": 160},
		{"fieldname": "file_number", "label": _("File Number"), "fieldtype": "Data", "width": 90},
		{"fieldname": "age_sex", "label": _("Age / Gender"), "fieldtype": "Data", "width": 110},
		{"fieldname": "blood_group", "label": _("Blood Group"), "fieldtype": "Data", "width": 90},
		{"fieldname": "admitted", "label": _("Admitted On"), "fieldtype": "Datetime", "width": 140},
		{"fieldname": "practitioner", "label": _("Practitioner"), "fieldtype": "Data", "width": 140},
		{"fieldname": "diagnosis", "label": _("Diagnosis"), "fieldtype": "Data", "width": 180},
		{"fieldname": "allergies", "label": _("Allergies"), "fieldtype": "Data", "width": 150},
		{"fieldname": "medicines", "label": _("Active Medication Orders"), "fieldtype": "Data", "width": 300},
		{"fieldname": "inpatient_record", "label": _("Inpatient Record"), "fieldtype": "Link", "options": "Inpatient Record", "width": 140},
	]


def get_rows(filters):
	conditions = {"status": ("in", ("Admitted", "Discharge Scheduled"))}
	if filters.get("company"):
		conditions["company"] = filters.company
	records = frappe.get_all(
		"Inpatient Record",
		filters=conditions,
		fields=["name", "patient", "patient_name", "admitted_datetime", "primary_practitioner", "blood_group", "dob", "gender"],
	)
	ward_filter = None
	if filters.get("ward"):
		ward_filter = frappe.db.get_value("Healthcare Service Unit", filters.ward, ["lft", "rgt"], as_dict=True)
	rows = []
	for record in records:
		bed = current_bed(record.name)
		ward = frappe.db.get_value("Healthcare Service Unit", bed, "parent_healthcare_service_unit") if bed else None
		if ward_filter:
			lft = frappe.db.get_value("Healthcare Service Unit", bed, "lft") if bed else None
			if not lft or not ward_filter.lft < lft < ward_filter.rgt:
				continue
		patient = frappe.db.get_value(
			"Patient", record.patient, ["shifa_file_number", "sex", "dob", "blood_group"], as_dict=True
		) or frappe._dict()
		rows.append(
			frappe._dict(
				ward=ward,
				bed=bed,
				patient_name=record.patient_name,
				file_number=patient.shifa_file_number,
				age_sex=" / ".join(x for x in (age(patient.dob or record.dob), _(patient.sex) if patient.sex else None) if x),
				blood_group=patient.blood_group or record.blood_group,
				admitted=record.admitted_datetime,
				practitioner=frappe.db.get_value("Healthcare Practitioner", record.primary_practitioner, "practitioner_name")
				if record.primary_practitioner
				else None,
				diagnosis=", ".join(diagnoses(record.name)),
				allergies=", ".join(allergies(record.patient)),
				medicine_list=medicines(record.name),
				inpatient_record=record.name,
			)
		)
	for row in rows:
		row.medicines = "؛ ".join(m["text"] for m in row.medicine_list)
	rows.sort(key=lambda r: (r.ward or "", r.bed or ""))
	return rows


def current_bed(inpatient_record):
	beds = frappe.get_all(
		"Inpatient Occupancy",
		filters={"parent": inpatient_record, "parenttype": "Inpatient Record", "left": 0},
		pluck="service_unit",
		order_by="check_in desc",
		limit=1,
	)
	return beds[0] if beds else None


def age(dob):
	if not dob:
		return None
	dob, today = getdate(dob), getdate(nowdate())
	years = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
	return _("{0} Years").format(years) if years else _("{0} Months").format(max(0, (today - dob).days // 30))


def diagnoses(inpatient_record):
	return frappe.get_all(
		"Patient Encounter Diagnosis",
		filters={"parent": inpatient_record, "parenttype": "Inpatient Record"},
		pluck="diagnosis",
	)


def allergies(patient):
	found = frappe.get_all("Patient Allergy", filters={"patient": patient, "status": "Active"}, pluck="allergy")
	note = frappe.db.get_value("Patient", patient, "allergies")
	if note:
		found.append(note.strip())
	return found


def medicines(inpatient_record):
	"""Each ordered medicine with its dose and the times still to give from today."""
	entries = frappe.db.sql(
		"""
		select e.drug, e.drug_name, e.dosage, e.dosage_form, e.date, e.time, e.instructions
		from `tabInpatient Medication Order Entry` e
		join `tabInpatient Medication Order` o on o.name = e.parent
		where o.inpatient_record = %s and o.docstatus = 1 and o.status not in ('Completed', 'Cancelled')
			and e.is_completed = 0 and e.date >= %s
		order by e.date, e.time
		""",
		(inpatient_record, nowdate()),
		as_dict=True,
	)
	by_drug = {}
	for entry in entries:
		key = (entry.drug, flt(entry.dosage), entry.dosage_form)
		item = by_drug.setdefault(
			key,
			{"drug": entry.drug_name or entry.drug, "dose": f"{flt(entry.dosage):g} {entry.dosage_form or ''}".strip(), "times": [], "instructions": entry.instructions},
		)
		if len(item["times"]) < 12:
			item["times"].append(f"{getdate(entry.date).strftime('%d/%m')} {format_time(entry.time, 'HH:mm')}")
	result = []
	for item in by_drug.values():
		item["text"] = f"{item['drug']} {item['dose']}"
		result.append(item)
	return result
