"""An appointment that books an operation is billed as that operation, not as a consultation.

Healthcare bills any appointment without a service template as a consultation, so booking the
operating room through an appointment (it names the operation in "Procedure") put the
surgeon's consultation fee on the patient's bill. Shifa names the operation as the appointment's
service instead: the booking bills the operation's own fee, once (Healthcare does not bill a
procedure made from an appointment again). When the operation was ordered by the doctor, the
order bills it, and the booking has nothing to bill."""

import frappe

TEMPLATE = "Clinical Procedure Template"


def bill_operation_not_consultation(doc, method=None):
	if doc.get("invoiced"):
		return
	if not doc.get("procedure_template"):
		# the operation was taken off the booking: it is a consultation again
		if doc.template_dt == TEMPLATE:
			doc.template_dt = doc.template_dn = None
		return
	if doc.template_dt and doc.template_dt != "Appointment Type":
		return
	if doc.get("service_request") or not frappe.db.get_value(TEMPLATE, doc.procedure_template, "is_billable"):
		doc.invoiced = 1
		return
	doc.template_dt = TEMPLATE
	doc.template_dn = doc.procedure_template
