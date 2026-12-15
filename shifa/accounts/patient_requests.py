"""Everything a patient still owes, for one click on the invoice: consultation, lab tests,
imaging, procedures, stay and other services, and the prescribed medicines."""

import frappe


@frappe.whitelist()
def get_unbilled_requests(patient: str, company: str, customer: str | None = None) -> list[dict]:
	"""Rows for Healthcare's Sales Invoice.set_healthcare_services, each with a label to show."""
	from healthcare.healthcare.utils import get_drugs_to_invoice

	from shifa.surgery.charges import get_healthcare_services_to_invoice

	rows = []
	for service in get_healthcare_services_to_invoice(patient, customer, company):
		rows.append(
			{
				"item": service.get("service"),
				"dt": service.get("reference_type"),
				"dn": service.get("reference_name"),
				"rate": service.get("rate"),
				"income_account": service.get("income_account"),
				"qty": service.get("qty"),
				"description": service.get("description"),
				"discount_percentage": service.get("discount_percentage"),
				"insurance_coverage": service.get("insurance_coverage"),
				"patient_insurance_policy": service.get("patient_insurance_policy"),
				"coverage_percentage": service.get("coverage_percentage"),
				"insurance_payor": service.get("insurance_payor"),
				"coverage_rate": service.get("coverage_rate"),
				"coverage_qty": service.get("coverage_qty"),
			}
		)
	for drug in get_drugs_to_invoice(patient, company, customer):
		rows.append(
			{
				"item": drug.get("drug_code"),
				"dt": drug.get("reference_type"),
				"dn": drug.get("reference_name"),
				"qty": drug.get("quantity"),
				"description": drug.get("description"),
			}
		)
	names = {r["item"] for r in rows if r["item"]}
	item_names = dict(frappe.get_all("Item", {"name": ("in", list(names))}, ["name", "item_name"], as_list=True))
	for row in rows:
		row["label"] = item_names.get(row["item"]) or row["item"]
	return [{k: v for k, v in row.items() if v not in (None, "")} for row in rows if row.get("item")]
