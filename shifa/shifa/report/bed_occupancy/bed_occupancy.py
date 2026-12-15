"""Every bed with who is in it, grouped by ward, plus occupancy totals. A bed a patient left
shows "Cleaning" until it is marked ready."""

import frappe
from frappe import _
from frappe.utils import date_diff, getdate, nowdate

from shifa.inpatient.cleaning import CLEANING
from shifa.management import ward_bed_conditions


def execute(filters=None):
	filters = frappe._dict(filters or {})
	rows = get_data(filters)
	return get_columns(), rows, None, get_chart(rows), get_summary(rows)


def get_columns():
	return [
		{"fieldname": "ward", "label": _("Ward"), "fieldtype": "Link", "options": "Healthcare Service Unit", "width": 170},
		{"fieldname": "bed", "label": _("Bed"), "fieldtype": "Link", "options": "Healthcare Service Unit", "width": 200},
		{"fieldname": "service_unit_type", "label": _("Type"), "fieldtype": "Data", "width": 120},
		{"fieldname": "occupancy_status", "label": _("Status"), "fieldtype": "Data", "width": 90},
		{"fieldname": "patient_name", "label": _("Patient Name"), "fieldtype": "Data", "width": 170},
		{"fieldname": "inpatient_record", "label": _("Inpatient Record"), "fieldtype": "Link", "options": "Inpatient Record", "width": 150},
		{"fieldname": "practitioner", "label": _("Practitioner"), "fieldtype": "Data", "width": 150},
		{"fieldname": "admitted_on", "label": _("Admitted On"), "fieldtype": "Date", "width": 100},
		{"fieldname": "days", "label": _("Days"), "fieldtype": "Int", "width": 60},
	]


def get_data(filters):
	conditions = {"inpatient_occupancy": 1, "is_group": 0}
	if filters.get("company"):
		conditions["company"] = filters.company
	if not filters.get("ward"):
		conditions = ward_bed_conditions(filters.get("company"))  # the emergency ward shows when chosen
	if filters.get("ward"):
		lft, rgt = frappe.db.get_value("Healthcare Service Unit", filters.ward, ["lft", "rgt"])
		conditions["lft"] = (">", lft)
		conditions["rgt"] = ("<", rgt)
	beds = frappe.get_all(
		"Healthcare Service Unit",
		filters=conditions,
		fields=["name", "parent_healthcare_service_unit", "service_unit_type", "occupancy_status"],
		order_by="parent_healthcare_service_unit asc, lft asc",
	)

	occupants = {}
	if beds:
		ip = frappe.qb.DocType("Inpatient Record")
		occ = frappe.qb.DocType("Inpatient Occupancy")
		for row in (
			frappe.qb.from_(occ)
			.join(ip)
			.on(occ.parent == ip.name)
			.select(occ.service_unit, occ.check_in, ip.name, ip.patient_name, ip.primary_practitioner)
			.where((occ.left == 0) & (ip.status == "Admitted") & occ.service_unit.isin([b.name for b in beds]))
			.run(as_dict=True)
		):
			occupants[row.service_unit] = row

	today = getdate(nowdate())
	rows = []
	for bed in beds:
		who = occupants.get(bed.name)
		cleaning = not who and bed.occupancy_status == CLEANING
		status = "Occupied" if who else CLEANING if cleaning else "Vacant"
		if filters.get("status") and filters.status != status:
			continue
		rows.append(
			frappe._dict(
				ward=bed.parent_healthcare_service_unit,
				bed=bed.name,
				service_unit_type=bed.service_unit_type,
				occupancy_status=_(status),
				occupied=bool(who),
				cleaning=cleaning,
				patient_name=who.patient_name if who else None,
				inpatient_record=who.name if who else None,
				practitioner=(
					frappe.db.get_value("Healthcare Practitioner", who.primary_practitioner, "practitioner_name")
					if who and who.primary_practitioner
					else None
				),
				admitted_on=getdate(who.check_in) if who else None,
				days=(date_diff(today, getdate(who.check_in)) + 1) if who else None,
			)
		)
	return rows


def get_summary(rows):
	total = len(rows)
	occupied = len([r for r in rows if r.occupied])
	cleaning = len([r for r in rows if r.cleaning])
	rate = round(occupied * 100 / total) if total else 0
	return [
		{"label": _("Beds"), "value": total, "datatype": "Int"},
		{"label": _("Occupied"), "value": occupied, "datatype": "Int", "indicator": "Red"},
		{"label": _("Vacant"), "value": total - occupied - cleaning, "datatype": "Int", "indicator": "Green"},
		{"label": _("Cleaning"), "value": cleaning, "datatype": "Int", "indicator": "Orange"},
		{"label": _("Occupancy %"), "value": rate, "datatype": "Percent", "indicator": "Blue"},
	]


def get_chart(rows):
	wards = {}
	for r in rows:
		ward = wards.setdefault(r.ward, [0, 0])
		ward[0 if r.occupied else 1] += 1
	if not wards:
		return None
	return {
		"data": {
			"labels": list(wards),
			"datasets": [
				{"name": _("Occupied"), "values": [v[0] for v in wards.values()]},
				{"name": _("Vacant"), "values": [v[1] for v in wards.values()]},
			],
		},
		"type": "bar",
		"barOptions": {"stacked": 1},
		"colors": ["#e24c4c", "#29cd42"],
	}
