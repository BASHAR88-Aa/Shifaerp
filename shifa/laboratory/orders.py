"""A doctor's lab order reaches the lab by itself.

When the encounter submits a lab Service Request, Shifa makes its Lab Test straight away, and
Healthcare then makes the Sample Collection, so "Samples To Collect" lists the patient without the
technician searching the doctor's orders."""

import frappe
from frappe import _

# Stored in Arabic, the language the lab works in.
SAMPLES = ["دم", "إدرار", "خروج", "مسحة", "سائل شوكي"]
DEFAULT_SAMPLE = "دم"


def setup_lab_orders():
	for sample in SAMPLES:
		if not frappe.db.exists("Lab Test Sample", sample):
			frappe.get_doc({"doctype": "Lab Test Sample", "sample": sample}).insert(ignore_permissions=True)
	frappe.db.set_single_value("Healthcare Settings", "create_sample_collection_for_lab_test", 1)
	for template in frappe.get_all(
		"Lab Test Template", filters={"sample": ("is", "not set"), "disabled": 0}, pluck="name"
	):
		frappe.db.set_value("Lab Test Template", template, "sample", DEFAULT_SAMPLE, update_modified=False)
	# Healthcare refuses to collect a sample of quantity 0
	for template in frappe.get_all(
		"Lab Test Template", filters={"sample": ("is", "set"), "sample_qty": ("<=", 0)}, pluck="name"
	):
		frappe.db.set_value("Lab Test Template", template, "sample_qty", 1, update_modified=False)


def default_template_sample(doc, method=None):
	"""Lab Test Template.before_validate: blood unless the lab chose another sample."""
	if not doc.sample and frappe.db.exists("Lab Test Sample", DEFAULT_SAMPLE):
		doc.sample = DEFAULT_SAMPLE
		doc.sample_qty = doc.sample_qty or 1  # Healthcare refuses a sample of quantity 0


def waits_for_payment(order):
	"""A clinic patient's test or scan starts once the cashier has billed it, so nobody leaves with
	results they never paid for. Emergency and inpatient orders go ahead and are billed at the end.
	`order` is a Service Request (doc, dict or name)."""
	if not frappe.db.get_single_value("Shifa Settings", "outpatient_pay_first"):
		return False
	if isinstance(order, str):
		order = frappe.db.get_value(
			"Service Request", order, ["billing_status", "inpatient_record", "emergency_record"], as_dict=True
		)
	if not order:
		return False
	return order.get("billing_status") != "Invoiced" and not order.get("inpatient_record") and not order.get(
		"emergency_record"
	)


def refuse_unpaid(doc, method=None):
	"""Lab Test / Observation before_insert: not for a clinic order the cashier has not billed yet."""
	order = doc.get("service_request")
	if order and waits_for_payment(order):
		frappe.throw(
			_("The patient has not paid for this request yet. Send them to the cashier first."),
			title=_("Payment Required"),
		)


def release_paid_orders(invoice, method=None):
	"""Sales Invoice.on_submit: the lab tests of the clinic orders just billed reach the lab."""
	for item in invoice.items:
		if item.get("reference_dt") == "Service Request" and item.get("reference_dn"):
			order = frappe.get_doc("Service Request", item.reference_dn)
			make_lab_test_for_order(order)


def make_lab_test_for_order(doc, method=None):
	"""Service Request.on_submit: the Lab Test (and so its sample) for a lab order."""
	if doc.template_dt != "Lab Test Template" or not doc.template_dn:
		return
	if frappe.db.get_single_value("Healthcare Settings", "process_service_request_only_if_paid"):
		if doc.billing_status != "Invoiced":
			return  # the cashier's invoice comes first; the lab makes the test from the paid order
	if waits_for_payment(doc):
		return  # made when the cashier submits the invoice (release_paid_orders)
	if frappe.db.exists("Lab Test", {"service_request": doc.name, "docstatus": ("!=", 2)}):
		return

	from healthcare.healthcare.doctype.service_request.service_request import make_lab_test

	frappe.db.savepoint("shifa_lab_order")
	mute = frappe.flags.mute_messages
	frappe.flags.mute_messages = True  # Healthcare's "Sample Collection created" note is for the lab, not the doctor
	try:
		lab_test = make_lab_test(doc.name)
		lab_test.insert(ignore_permissions=True)
	except Exception:  # noqa: BLE001
		# The order is still on the lab's "New Lab Orders" list, so the doctor's encounter goes on.
		frappe.db.rollback(save_point="shifa_lab_order")
		frappe.log_error(title=_("Lab test not created for order {0}").format(doc.name))
	finally:
		frappe.flags.mute_messages = mute
