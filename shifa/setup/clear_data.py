"""Start over with clean records: delete every patient and every transaction, keep the setup.

After a hospital has tried Shifa with test patients (or the demo hospital), it wants to start real
work on the same site without redoing the setup. This deletes patients and what happened to them
(appointments, visits, lab tests, admissions, invoices, payments, journal entries, stock movements,
payroll runs, ...) and keeps everything the hospital set up: the company and its accounts, doctors,
staff and their logins, wards and beds, ambulances and instrument sets, items, medicines, prices,
contracts and settings.

A database backup is taken first, and numbering starts again from 1 (invoices, patients, file numbers).
Documents are removed straight from the database, the way ERPNext's own "Delete Transactions" does,
so submitted and cancelled documents go too without being cancelled one by one."""

import os
import re

import frappe
from frappe import _

CONFIRM_WORD = "تصفير"

# Patients and what happened to them. Masters such as lab test templates, medications, service units
# and practitioners are kept.
PATIENT_RECORDS = [
	"Patient Appointment",
	"Patient Encounter",
	"Vital Signs",
	"Lab Test",
	"Sample Collection",
	"Observation",
	"Diagnostic Report",
	"Service Request",
	"Medication Request",
	"Clinical Procedure",
	"Clinical Note",
	"Patient Assessment",
	"Treatment Counselling",
	"Therapy Plan",
	"Therapy Session",
	"Nursing Task",
	"Nursing Care Plan",
	"Intake Output Entry",
	"Medication Administration",
	"Medication Alert Log",
	"Inpatient Medication Order",
	"Inpatient Medication Entry",
	"ICU Flowsheet",
	"SOFA Score",
	"ICU Ventilator Day",
	"Pregnancy",
	"Delivery Record",
	"Growth Measurement",
	"Milestone Checklist",
	"Vaccination",
	"Dental Treatment Plan",
	"Dental Chart",
	"Eye Examination",
	"Dialysis Session",
	"Dialysis Patient",
	"Blood Request",
	"Blood Unit",
	"Blood Donation",
	"Blood Donor",
	"Diet Order",
	"Meal Sheet",
	"Ambulance Trip",
	"Sterilization Cycle",
	"Inpatient Record",
	"Discharge Summary",
	"Emergency Record",
	"Shift Handover",
	"Fee Validity",
	"Patient Medical Record",
	"Patient Allergy",
	"Patient Insurance Policy",
	"Patient Insurance Coverage",
	"Insurance Claim",
	"Healthcare Payment Record",
	"ABDM Request",
	"Patient Package",
	"Patient Consent",
	"Medical Certificate",
	"WhatsApp Message",
	"Dhamani Eligibility Check",
	"Lab Analyzer Message",
	"AI Usage Log",
	"Patient",
]

ACCOUNTS = [
	"Dhamani Claim",
	"Online Payment Transaction",
	"Sales Invoice",
	"POS Invoice",
	"Purchase Invoice",
	"Payment Entry",
	"Journal Entry",
	"Payment Request",
	"Payment Order",
	"Dunning",
	"Bank Transaction",
	"Cashier Closing",
	"Cashier Shift",
	"POS Opening Entry",
	"POS Closing Entry",
	"POS Invoice Merge Log",
	"Invoice Discounting",
	"Exchange Rate Revaluation",
	"Period Closing Voucher",
	"Process Period Closing Voucher",
	"Process Deferred Accounting",
	"Process Payment Reconciliation",
	"Process Payment Reconciliation Log",
	"Unreconcile Payment",
	"Repost Payment Ledger",
	"Repost Accounting Ledger",
	"GL Entry",
	"Payment Ledger Entry",
	"Advance Payment Ledger Entry",
	"Account Closing Balance",
]

SELLING_BUYING = [
	"Quotation",
	"Sales Order",
	"Supplier Quotation",
	"Request for Quotation",
	"Purchase Order",
]

STOCK = [
	"Material Request",
	"Stock Entry",
	"Purchase Receipt",
	"Delivery Note",
	"Stock Reconciliation",
	"Landed Cost Voucher",
	"Pick List",
	"Packing Slip",
	"Quality Inspection",
	"Shipment",
	"Delivery Trip",
	"Repost Item Valuation",
	"Stock Reservation Entry",
	"Stock Closing Entry",
	"Stock Closing Balance",
	"Serial and Batch Bundle",
	"Stock Ledger Entry",
	"Serial No",
	"Batch",
	"Bin",
]

# Day-to-day HR and payroll. Salary structures, leave policies and their assignments are setup and stay.
HR = [
	"Attendance",
	"Attendance Request",
	"Employee Checkin",
	"Leave Application",
	"Leave Encashment",
	"Compensatory Leave Request",
	"Shift Request",
	"Expense Claim",
	"Employee Advance",
	"Overtime Slip",
	"Timesheet",
	"On Call Duty",
	"Additional Salary",
	"Employee Incentive",
	"Retention Bonus",
	"Gratuity",
	"Arrear",
	"Payroll Correction",
	"Salary Withholding",
	"Salary Slip",
	"Payroll Entry",
]

TRANSACTIONS = PATIENT_RECORDS + ACCOUNTS + SELLING_BUYING + STOCK + HR

# The leave ledger also holds the allocations, which are setup: only the leave taken goes.
LEAVE_TAKEN = ("Leave Application", "Leave Encashment")

PATIENT_FILE_SERIES = "SHIFA-FILE-"


@frappe.whitelist()
def start_clear(confirm: str) -> None:
	"""Shifa Settings > Clear Patients and Transactions. Runs in the background and tells the user
	when it is done, with the backup it took first."""
	frappe.only_for("System Manager")
	if (confirm or "").strip() != CONFIRM_WORD:
		frappe.throw(_("Type {0} to confirm.").format(CONFIRM_WORD))
	frappe.enqueue(
		"shifa.setup.clear_data.clear_for", user=frappe.session.user, queue="long", timeout=3600, job_id="shifa_clear", deduplicate=True
	)


def clear_for(user):
	try:
		result = clear_patients_and_transactions()
	except Exception:
		frappe.db.rollback()
		frappe.log_error("Shifa clear patients and transactions")
		frappe.publish_realtime("shifa_data_cleared", {"error": frappe.get_traceback()[-600:]}, user=user)
		return
	frappe.publish_realtime("shifa_data_cleared", result, user=user)


def clear_patients_and_transactions(backup=True, commit=True):
	"""Returns the backup file and how many records of each kind were deleted."""
	backup_file = take_backup() if backup else None
	doctypes = [dt for dt in TRANSACTIONS if frappe.db.exists("DocType", dt) and frappe.db.table_exists(dt)]

	patients = frappe.get_all("Patient", fields=["name", "customer", "user_id"])
	customers = {p.customer for p in patients if p.customer}
	portal_users = {p.user_id for p in patients if p.user_id}

	deleted = {}
	for doctype in doctypes:
		count = clear_doctype(doctype)
		if count:
			deleted[doctype] = count

	frappe.db.set_value(
		"Healthcare Service Unit", {"occupancy_status": ("in", ("Occupied", "Cleaning"))}, "occupancy_status", "Vacant"
	)
	reset_support_services()
	reset_series(PATIENT_FILE_SERIES)
	delete_contacts_of({"Patient"} | ({"Customer"} if customers else set()), customers)
	deleted_customers = delete_patient_customers(customers)
	if deleted_customers:
		deleted["Customer"] = deleted_customers
	delete_portal_users(portal_users)

	if commit:
		frappe.db.commit()
	frappe.clear_cache()
	return {"backup": backup_file, "deleted": deleted}


def reset_support_services():
	"""Ambulances back in service, and instrument sets without the cycles and issues just deleted."""
	if frappe.db.table_exists("Ambulance"):
		frappe.db.set_value("Ambulance", {"status": "On Mission"}, "status", "Available")
	if frappe.db.table_exists("Instrument Set"):
		frappe.db.delete("Instrument Set Issue", {"parenttype": "Instrument Set"})
		frappe.db.set_value(
			"Instrument Set", {"last_cycle": ("is", "set")}, {"last_cycle": None, "issued_to": None, "issue_reference": None}
		)


def take_backup():
	from frappe.utils.backups import new_backup

	backup = new_backup(ignore_files=True, force=True)
	frappe.db.commit()
	return "private/backups/" + os.path.basename(backup.backup_path_db)


def clear_doctype(doctype):
	names = frappe.get_all(doctype, pluck="name")
	if not names:
		return 0
	meta = frappe.get_meta(doctype)
	for table in {df.options for df in meta.get_table_fields()}:
		frappe.db.delete(table, {"parenttype": doctype})
	if doctype in LEAVE_TAKEN and frappe.db.table_exists("Leave Ledger Entry"):
		frappe.db.delete("Leave Ledger Entry", {"transaction_type": doctype})
	frappe.db.delete(doctype)
	delete_traces(doctype)
	reset_series_of(names)
	return len(names)


def delete_traces(doctype):
	"""History, comments, assignments and attachments of the deleted documents."""
	frappe.db.delete("Version", {"ref_doctype": doctype})
	frappe.db.delete("Comment", {"reference_doctype": doctype})
	frappe.db.delete("ToDo", {"reference_type": doctype})
	frappe.db.delete("Notification Log", {"document_type": doctype})
	frappe.db.delete("Communication", {"reference_doctype": doctype})
	for name in frappe.get_all("File", filters={"attached_to_doctype": doctype}, pluck="name"):
		frappe.delete_doc("File", name, ignore_permissions=True, force=True, delete_permanently=True)


def reset_series_of(names):
	"""Numbering starts again from 1: ACC-SINV-2026-00028 resets series ACC-SINV-2026-."""
	prefixes = {m.group(1) for name in names if (m := re.match(r"^(.*?)\d+$", name))}
	for prefix in prefixes:
		reset_series(prefix)


def reset_series(prefix):
	frappe.db.sql("update `tabSeries` set current = 0 where name = %s", prefix)


def delete_contacts_of(doctypes, customers):
	"""Patients get a contact linked to the patient and their customer. Delete a contact only when
	every link it has is to a deleted patient or customer."""
	for table in ("Contact", "Address"):
		parents = frappe.get_all(
			"Dynamic Link", filters={"parenttype": table, "link_doctype": ["in", list(doctypes)]}, pluck="parent", distinct=True
		)
		for parent in parents:
			links = frappe.get_all("Dynamic Link", filters={"parenttype": table, "parent": parent}, fields=["link_doctype", "link_name"])
			if all(link.link_doctype == "Patient" or (link.link_doctype == "Customer" and link.link_name in customers) for link in links):
				for child in {df.options for df in frappe.get_meta(table).get_table_fields()}:
					frappe.db.delete(child, {"parenttype": table, "parent": parent})
				frappe.db.delete(table, {"name": parent})


def delete_patient_customers(customers):
	"""A patient's customer exists only for the patient's invoices. One that is also used elsewhere
	(say a contracted company was linked as a patient's customer) stays."""
	count = 0
	for customer in customers:
		if not frappe.db.exists("Customer", customer) or is_used_elsewhere(customer):
			continue
		for table in {df.options for df in frappe.get_meta("Customer").get_table_fields()}:
			frappe.db.delete(table, {"parenttype": "Customer", "parent": customer})
		frappe.db.delete("Customer", {"name": customer})
		frappe.db.delete("Version", {"ref_doctype": "Customer", "docname": customer})
		count += 1
	return count


def is_used_elsewhere(customer):
	return frappe.db.table_exists("Payer Contract") and bool(frappe.db.exists("Payer Contract", {"customer": customer}))


def delete_portal_users(users):
	for user in users:
		if frappe.db.get_value("User", user, "user_type") != "Website User":
			continue
		try:
			frappe.delete_doc("User", user, ignore_permissions=True, force=True)
		except Exception:
			frappe.db.set_value("User", user, "enabled", 0)
