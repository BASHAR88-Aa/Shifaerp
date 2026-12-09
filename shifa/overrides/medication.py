"""Finding the stock Item behind a Medication, for the Drug Prescription's "Drug Code".

Marley's search only joins on the Linked Items row's hidden "item" column, which it fills
in only in some save paths. A row whose Item was typed into "Item Code", or an Item named by
naming series (name differs from item_code), then never shows up and the field stays empty.
Shifa matches the row on either column, and the Item on its name or its item code. When a
search finds no linked Item, it falls back to enabled stock Items so the
doctor is never stuck, marking them as not linked yet.
"""

import frappe
from frappe import _
from frappe.query_builder.functions import Coalesce
from healthcare.healthcare.doctype.medication_alert_log.medication_alert_log import get_allergy_flagged
from healthcare.healthcare.doctype.patient_encounter.patient_encounter import (
	get_actual_quantities,
	get_default_warehouse,
	get_permitted_patient,
	get_search_columns,
)

from shifa.setup.stores import pharmacy_warehouse


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_medications_query(doctype, txt, searchfield, start, page_len, filters):
	filters = filters or {}
	rows = get_linked_medication_items(txt, start, page_len, filters)
	unlinked = False
	if not rows:
		rows = get_unlinked_stock_items(txt, start, page_len)
		unlinked = True

	# the stock the doctor sees is the pharmacy's, not the company's default store (often empty)
	company = filters.get("company") or frappe.defaults.get_user_default("Company")
	warehouse = pharmacy_warehouse(company) or get_default_warehouse(company)
	quantities = get_actual_quantities([row.item for row in rows], warehouse)
	patient = get_permitted_patient(filters)
	flagged = get_allergy_flagged(patient, {row.parent for row in rows if row.parent})

	results = []
	for row in rows:
		columns = get_search_columns(row, warehouse, quantities, flagged)
		if unlinked:
			columns += (f"<br><span class='indicator-pill orange'>{_('Not linked to this medication')}</span>",)
		results.append(columns)
	return tuple(results)


def get_linked_medication_items(txt, start, page_len, filters):
	linked = frappe.qb.DocType("Medication Linked Item")
	item = frappe.qb.DocType("Item")
	row_item = Coalesce(linked.item, linked.item_code)
	query = (
		frappe.qb.select(item.name.as_("item"), linked.brand, linked.manufacturer, linked.parent)
		.distinct()
		.from_(linked)
		.inner_join(item)
		.on((item.name == row_item) | (item.item_code == row_item))
		.where(linked.parenttype == "Medication")
		.where(item.disabled == 0)
		.orderby(item.name)
		.limit(page_len)
		.offset(start)
	)

	medication = filters.get("medication") or filters.get("name")
	if medication:
		query = query.where(linked.parent == medication)
	if filters.get("is_stock_item"):
		query = query.where(item.is_stock_item == 1)
	if txt:
		pattern = f"%{txt}%"
		query = query.where(
			item.name.like(pattern)
			| item.item_name.like(pattern)
			| linked.brand.like(pattern)
			| linked.manufacturer.like(pattern)
		)
	return query.run(as_dict=True)


def get_unlinked_stock_items(txt, start, page_len):
	item = frappe.qb.DocType("Item")
	query = (
		frappe.qb.select(item.name.as_("item"), item.brand)
		.from_(item)
		.where(item.disabled == 0)
		.where(item.is_stock_item == 1)
		.where(item.has_variants == 0)
		.orderby(item.name)
		.limit(page_len)
		.offset(start)
	)
	if txt:
		pattern = f"%{txt}%"
		query = query.where(item.name.like(pattern) | item.item_name.like(pattern))
	rows = query.run(as_dict=True)
	for row in rows:
		row.manufacturer = None
		row.parent = None
	return rows


@frappe.whitelist()
def drug_code_for(medication: str) -> str | None:
	"""The pharmacy Item a prescription row of this medication bills and dispenses.

	A medication the hospital typed in by hand often has no linked Item, and the doctor then
	could not save the encounter ("Drug Code is required"), with nothing on the screen to fix it.
	Such a medication gets an Item of its own, linked to it, the way Healthcare links the items it
	makes. A medication with several Items returns none: the doctor picks the brand."""
	frappe.has_permission("Medication", "read", medication, throw=True)
	items = _linked_items(medication)
	if len(items) == 1:
		return items[0]
	if items:
		return None

	doc = frappe.get_doc("Medication", medication)
	if not doc.is_orderable:
		return None
	item_code = medication
	row = {"item_code": item_code, "item_group": "Drug", "is_billable": 1, "rate": 0}
	if frappe.db.exists("Item", item_code):
		# the pharmacy already made an Item of that name: link it as it is, unless another medication has it
		if frappe.db.exists("Medication Linked Item", {"item": item_code, "parenttype": "Medication"}):
			return None
		row["stock_uom"] = frappe.db.get_value("Item", item_code, "stock_uom")
	doc.append("linked_items", row)
	doc.price_list = doc.price_list or frappe.db.get_single_value("Selling Settings", "selling_price_list")
	doc.flags.ignore_permissions = True
	doc.save()
	items = _linked_items(medication)
	return items[0] if len(items) == 1 else None


def _linked_items(medication):
	linked = frappe.get_all(
		"Medication Linked Item",
		filters={"parent": medication, "parenttype": "Medication"},
		fields=["item", "item_code"],
		order_by="idx",
	)
	items = []
	for row in linked:
		code = row.item or row.item_code
		name = code and (
			frappe.db.get_value("Item", code, "name") or frappe.db.get_value("Item", {"item_code": code}, "name")
		)
		if name and not frappe.db.get_value("Item", name, "disabled"):
			items.append(name)
	return items
