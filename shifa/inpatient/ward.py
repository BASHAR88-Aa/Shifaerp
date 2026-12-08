"""Create a ward and its beds in one step instead of one record per bed."""

import frappe
from frappe import _
from frappe.utils import cint

MAX_BEDS = 200


@frappe.whitelist()
def create_ward(ward_name, service_unit_type, bed_count, company, parent=None, bed_prefix=None):
	frappe.has_permission("Healthcare Service Unit", "create", throw=True)
	bed_count = cint(bed_count)
	if not 1 <= bed_count <= MAX_BEDS:
		frappe.throw(_("Number of beds must be between 1 and {0}").format(MAX_BEDS))
	if not frappe.db.get_value("Healthcare Service Unit Type", service_unit_type, "inpatient_occupancy"):
		frappe.throw(_("{0} is not an inpatient bed type").format(frappe.bold(service_unit_type)))

	parent = parent or _root_service_unit(company)
	ward = frappe.get_doc(
		{
			"doctype": "Healthcare Service Unit",
			"healthcare_service_unit_name": ward_name,
			"is_group": 1,
			"parent_healthcare_service_unit": parent,
			"company": company,
		}
	).insert()

	prefix = bed_prefix or ward_name
	# The beds are named in the hospital's language, even when an English-speaking admin
	# (or the English setup wizard) makes the ward.
	bed_word = _("Bed", lang=frappe.db.get_single_value("System Settings", "language") or "ar")
	beds = []
	for number in range(1, bed_count + 1):
		bed = frappe.get_doc(
			{
				"doctype": "Healthcare Service Unit",
				"healthcare_service_unit_name": f"{prefix} - {bed_word} {number}",
				"is_group": 0,
				"parent_healthcare_service_unit": ward.name,
				"service_unit_type": service_unit_type,
				"company": company,
			}
		).insert()
		beds.append(bed.name)
	return {"ward": ward.name, "beds": beds}


def _root_service_unit(company):
	filters = {"is_group": 1, "parent_healthcare_service_unit": ("in", ("", None))}
	root = frappe.db.get_value("Healthcare Service Unit", filters, "name")
	if root:
		return root
	# Marley Health normally makes this root when a company is created; recreate it if missing.
	return (
		frappe.get_doc(
			{
				"doctype": "Healthcare Service Unit",
				"healthcare_service_unit_name": "All Healthcare Service Units",
				"is_group": 1,
				"company": company,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)
