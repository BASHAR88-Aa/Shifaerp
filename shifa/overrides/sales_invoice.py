import frappe
from frappe import _
from frappe.utils import flt

from shifa.accounts.surcharge import apply_surcharge
from shifa.emergency_room.medicines import use_emergency_store
from shifa.inpatient.bed_days import bed_days
from shifa.setup.stores import hospital_stores, pharmacy_warehouse

# Lines a pharmacist pulls from a doctor's prescription.
PRESCRIPTION_REFERENCES = ("Medication Request", "Drug Prescription")
MEDICATION_ACTIVE = "active-Medication Request Status"
MEDICATION_COMPLETED = "completed-Medication Request Status"


def before_validate(doc, method=None):
	set_pharmacy_stock(doc)
	use_patient_deposits(doc)
	apply_surcharge(doc)


def use_patient_deposits(doc):
	"""A patient's deposit (an inpatient's advance) pays their invoices. Without this every invoice
	of the stay stayed unpaid and the deposit unallocated until the cashier linked them by hand."""
	if doc.docstatus == 0 and doc.get("patient") and not doc.get("is_return") and not doc.get("is_pos"):
		doc.allocate_advances_automatically = 1


def on_submit(doc, method=None):
	set_medication_request_status(doc)


def on_cancel(doc, method=None):
	set_medication_request_status(doc)


def set_pharmacy_stock(doc):
	"""A dispensed prescription leaves the pharmacy's shelf. "Get Items From > Prescriptions" left
	Update Stock off and the company's default store on the line, so the pharmacy's stock never
	went down."""
	if doc.docstatus != 0 or doc.get("is_return"):
		return
	pharmacy = pharmacy_warehouse(doc.company)
	stores = hospital_stores(doc.company)
	dispensed = []
	for item in doc.items:
		if item.get("reference_dt") not in PRESCRIPTION_REFERENCES:
			continue
		if not frappe.get_cached_value("Item", item.item_code, "is_stock_item"):
			continue
		dispensed.append(item)
		# a store the pharmacist picked on purpose is kept; ERPNext's own default store is not one
		if pharmacy and item.warehouse not in stores:
			item.warehouse = pharmacy
	if dispensed:
		doc.update_stock = 1
		if pharmacy and doc.get("set_warehouse") not in stores:
			doc.set_warehouse = pharmacy
		use_emergency_store(doc, dispensed)


def set_medication_request_status(doc):
	"""A fully dispensed medication request is done; Healthcare only tracked its billing."""
	requests = {
		item.reference_dn
		for item in doc.items
		if item.get("reference_dt") == "Medication Request" and item.get("reference_dn")
	}
	for name in requests:
		request = frappe.db.get_value(
			"Medication Request", name, ["status", "quantity", "qty_invoiced"], as_dict=True
		)
		if not request:
			continue
		dispensed = flt(request.quantity) and flt(request.qty_invoiced) >= flt(request.quantity)
		if dispensed and request.status == MEDICATION_ACTIVE:
			frappe.db.set_value("Medication Request", name, "status", MEDICATION_COMPLETED)
		elif not dispensed and request.status == MEDICATION_COMPLETED:
			frappe.db.set_value("Medication Request", name, "status", MEDICATION_ACTIVE)


def validate(doc, method=None):
	set_bed_days(doc)
	set_line_practitioners(doc)
	warn_zero_prices(doc)


def zero_priced(doc):
	"""Lines billed at zero because the item has no price; a line made free on purpose (a
	discount, a package, a free item) is not one."""
	return [
		item
		for item in doc.items
		if not flt(item.rate)
		and not flt(item.price_list_rate)
		and not flt(item.get("discount_percentage"))
		and not item.get("is_free_item")
	]


def warn_zero_prices(doc):
	"""The cashier saw nothing wrong when a service without a price went on the bill at zero."""
	if doc.get("is_return"):
		return
	lines = zero_priced(doc)
	if not lines:
		return
	names = ", ".join(frappe.bold(item.item_name or item.item_code) for item in lines)
	frappe.msgprint(
		_("These have no price and are billed at zero: {0}. Ask the manager to set their price (report: Items Without Price).").format(
			names
		),
		title=_("Items Without Price"),
		indicator="orange",
		alert=False,
	)


# Where each billed service records its doctor.
PRACTITIONER_FIELDS = ("practitioner", "primary_practitioner", "healthcare_practitioner")


def practitioner_of(reference_dt, reference_dn):
	"""The doctor of the appointment, test or order a billed line comes from."""
	if not reference_dt or not reference_dn or not frappe.db.exists("DocType", reference_dt):
		return None
	meta = frappe.get_meta(reference_dt)
	for field in PRACTITIONER_FIELDS:
		df = meta.get_field(field)
		if df and df.options == "Healthcare Practitioner":
			return frappe.db.get_value(reference_dt, reference_dn, field)
	return None


def set_line_practitioners(doc):
	"""Lines billed through "Get Items From" or "Bill Consultation Fee" carried no doctor, so the
	Doctor Shares report left those services out."""
	for item in doc.items:
		if item.meta.has_field("practitioner") and not item.get("practitioner"):
			item.practitioner = practitioner_of(item.get("reference_dt"), item.get("reference_dn"))


def set_bed_days(doc):
	"""Bill each bed occupancy by the hospital's bed-day rule (Shifa Settings), matching the
	Inpatient Statement. Healthcare itself bills hours / 24."""
	changed = False
	for item in doc.items:
		if item.get("reference_dt") != "Inpatient Occupancy" or flt(item.qty) <= 0 or not item.get("reference_dn"):
			continue
		occupancy = frappe.db.get_value(
			"Inpatient Occupancy", item.reference_dn, ["check_in", "check_out", "left"], as_dict=True
		)
		if not occupancy or not occupancy.check_in:
			continue
		days = bed_days(occupancy.check_in, occupancy.check_out if occupancy.left else None)
		if days != flt(item.qty):
			item.qty = days
			changed = True
	if changed:
		doc.calculate_taxes_and_totals()


@frappe.whitelist()
def latest_prescription(patient: str) -> str | None:
	"""The patient's latest submitted encounter that still has a medicine to dispense."""
	frappe.has_permission("Patient", "read", patient, throw=True)
	pending = frappe.get_all(
		"Medication Request",
		filters={"patient": patient, "docstatus": 1, "billing_status": ("!=", "Invoiced"), "order_group": ("is", "set")},
		fields=["order_group"],
		order_by="creation desc",
		limit=1,
	)
	return pending[0].order_group if pending else None
