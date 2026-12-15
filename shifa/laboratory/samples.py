"""A lab test's sample leaves "Samples To Collect" once it is collected.

Healthcare tracks collection row by row in the Sample Collection's observation table, and works out
the status from those rows. The sample a Lab Test makes has no rows, so Healthcare leaves it Pending
for ever, even after the lab submits it, and "Samples To Collect" keeps listing the patient. Here a
sample without rows is Collected once it is submitted, and a submitted lab test submits its sample:
the test could not have had a result without one."""

import frappe
from frappe import _
from frappe.utils import now_datetime


def collection_status(doc, method=None):
	"""Sample Collection.validate, after Healthcare has set the status from the (empty) rows."""
	if doc.get("observation_sample_collection"):
		return
	if doc.docstatus == 1:
		doc.status = "Collected"
		doc.collected_time = doc.collected_time or now_datetime()
		doc.collected_by = doc.collected_by or frappe.session.user


def collect_lab_test_sample(lab_test, method=None):
	"""Lab Test.on_submit: the sample of a test with a result was collected."""
	if lab_test.get("sample"):
		collect_sample(lab_test.sample)


def collect_sample(name):
	sample = frappe.get_doc("Sample Collection", name)
	if sample.docstatus != 0 or sample.get("observation_sample_collection"):
		return  # done already, or collected row by row through Healthcare's own flow
	frappe.db.savepoint("shifa_collect_sample")
	try:
		sample.flags.ignore_permissions = True
		sample.submit()
	except Exception:  # noqa: BLE001
		# The result still goes out; the lab can submit the sample by hand.
		frappe.db.rollback(save_point="shifa_collect_sample")
		frappe.log_error(title=_("Sample {0} not marked collected").format(name))


def mark_collected_samples():
	"""For a patch: samples left Pending before this fix."""
	for name in frappe.get_all(
		"Sample Collection", filters={"docstatus": 1, "status": ("!=", "Collected")}, pluck="name"
	):
		if not frappe.db.exists("Observation Sample Collection", {"parent": name}):
			frappe.db.set_value("Sample Collection", name, "status", "Collected", update_modified=False)
	for name in frappe.get_all(
		"Lab Test", filters={"docstatus": 1, "sample": ("is", "set")}, pluck="sample", distinct=True
	):
		if frappe.db.get_value("Sample Collection", name, "docstatus") == 0:
			collect_sample(name)
