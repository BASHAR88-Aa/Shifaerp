"""Controlled Drugs Register: every dispensing of an item marked "Controlled Drug" (narcotics and
psychotropics), with the patient, the prescribing doctor, the batch and the store's balance after it.

Dispensing is what leaves the hospital's stock for a patient: a pharmacy invoice (returns come
back as negative quantities) or a ward dose given from the ward store (Material Issue). Transfers
between the hospital's own stores are not dispensing and are left out."""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate

SALES_VOUCHERS = ("Sales Invoice", "POS Invoice", "Delivery Note")


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.from_date = getdate(filters.get("from_date") or add_days(nowdate(), -30))
	filters.to_date = getdate(filters.get("to_date") or nowdate())
	return get_columns(), get_data(filters)


def get_columns():
	return [
		{"fieldname": "posting_datetime", "label": _("Date"), "fieldtype": "Datetime", "width": 150},
		{"fieldname": "item_code", "label": _("Item"), "fieldtype": "Link", "options": "Item", "width": 150},
		{"fieldname": "item_name", "label": _("Item Name"), "fieldtype": "Data", "width": 180},
		{"fieldname": "batch_no", "label": _("Batch"), "fieldtype": "Data", "width": 110},
		{"fieldname": "qty", "label": _("Qty"), "fieldtype": "Float", "width": 80},
		{"fieldname": "stock_uom", "label": _("UOM"), "fieldtype": "Link", "options": "UOM", "width": 70},
		{"fieldname": "patient", "label": _("Patient"), "fieldtype": "Link", "options": "Patient", "width": 130},
		{"fieldname": "patient_name", "label": _("Patient Name"), "fieldtype": "Data", "width": 160},
		{
			"fieldname": "practitioner",
			"label": _("Prescribed By"),
			"fieldtype": "Link",
			"options": "Healthcare Practitioner",
			"width": 150,
		},
		{"fieldname": "warehouse", "label": _("Warehouse"), "fieldtype": "Link", "options": "Warehouse", "width": 150},
		{"fieldname": "balance_qty", "label": _("Balance After"), "fieldtype": "Float", "width": 100},
		{"fieldname": "voucher_type", "label": _("Voucher Type"), "fieldtype": "Data", "width": 120},
		{
			"fieldname": "voucher_no",
			"label": _("Voucher No"),
			"fieldtype": "Dynamic Link",
			"options": "voucher_type",
			"width": 160,
		},
		{"fieldname": "dispensed_by", "label": _("Dispensed By"), "fieldtype": "Link", "options": "User", "width": 150},
	]


def get_data(filters):
	conditions = ["item.shifa_controlled_drug = 1", "sle.is_cancelled = 0", "sle.posting_date between %(from_date)s and %(to_date)s"]
	if filters.get("company"):
		conditions.append("sle.company = %(company)s")
	if filters.get("item_code"):
		conditions.append("sle.item_code = %(item_code)s")
	if filters.get("warehouse"):
		conditions.append("sle.warehouse = %(warehouse)s")
	entries = frappe.db.sql(
		f"""
		select sle.name, sle.posting_datetime, sle.item_code, item.item_name, sle.actual_qty, sle.stock_uom,
			sle.warehouse, sle.qty_after_transaction, sle.voucher_type, sle.voucher_no, sle.voucher_detail_no,
			sle.batch_no, sle.serial_and_batch_bundle, sle.owner, se.purpose
		from `tabStock Ledger Entry` sle
		inner join `tabItem` item on item.name = sle.item_code
		left join `tabStock Entry` se on sle.voucher_type = 'Stock Entry' and se.name = sle.voucher_no
		where {" and ".join(conditions)}
			and (
				sle.voucher_type in %(sales)s
				or (sle.voucher_type = 'Stock Entry' and se.purpose = 'Material Issue' and sle.actual_qty < 0)
			)
		order by sle.posting_datetime, sle.creation
		""",
		{**filters, "sales": SALES_VOUCHERS},
		as_dict=True,
	)
	rows = []
	for sle in entries:
		patient, practitioner = patient_and_doctor(sle)
		if filters.get("patient") and patient != filters.patient:
			continue
		rows.append(
			frappe._dict(
				posting_datetime=sle.posting_datetime,
				item_code=sle.item_code,
				item_name=sle.item_name,
				batch_no=batches(sle),
				qty=-flt(sle.actual_qty),
				stock_uom=sle.stock_uom,
				patient=patient,
				patient_name=frappe.db.get_value("Patient", patient, "patient_name") if patient else None,
				practitioner=practitioner,
				warehouse=sle.warehouse,
				balance_qty=flt(sle.qty_after_transaction),
				voucher_type=sle.voucher_type,
				voucher_no=sle.voucher_no,
				dispensed_by=sle.owner,
			)
		)
	return rows


def batches(sle):
	if sle.batch_no:
		return sle.batch_no
	if not sle.serial_and_batch_bundle:
		return None
	names = frappe.get_all(
		"Serial and Batch Entry", filters={"parent": sle.serial_and_batch_bundle}, pluck="batch_no", order_by="idx"
	)
	return ", ".join(n for n in dict.fromkeys(names) if n) or None


def patient_and_doctor(sle):
	"""Who received the medicine, and the doctor whose order it was."""
	if sle.voucher_type in SALES_VOUCHERS:
		patient = frappe.db.get_value(sle.voucher_type, sle.voucher_no, "patient") if frappe.get_meta(
			sle.voucher_type
		).has_field("patient") else None
		practitioner = None
		if sle.voucher_detail_no and sle.voucher_type == "Sales Invoice":
			reference_dt, reference_dn = frappe.db.get_value(
				"Sales Invoice Item", sle.voucher_detail_no, ["reference_dt", "reference_dn"]
			) or (None, None)
			if reference_dt and reference_dn and frappe.get_meta(reference_dt).has_field("practitioner"):
				practitioner = frappe.db.get_value(reference_dt, reference_dn, "practitioner")
		return patient, practitioner
	# a ward dose: the Inpatient Medication Entry row behind the stock entry line
	detail = sle.voucher_detail_no and frappe.db.get_value(
		"Stock Entry Detail", sle.voucher_detail_no, ["patient", "inpatient_medication_entry_child"], as_dict=True
	)
	if not detail:
		return None, None
	patient, order = detail.patient, None
	if detail.inpatient_medication_entry_child:
		patient_row, order = frappe.db.get_value(
			"Inpatient Medication Entry Detail", detail.inpatient_medication_entry_child, ["patient", "against_imo"]
		) or (None, None)
		patient = patient or patient_row
	practitioner = frappe.db.get_value("Inpatient Medication Order", order, "practitioner") if order else None
	return patient, practitioner
