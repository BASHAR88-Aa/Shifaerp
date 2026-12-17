"""Physiotherapy, on Marley Health's Therapy Plan and Therapy Session.

Marley already has the plan (therapy types and number of sessions, completed sessions counted when a
session is submitted, status), the session (therapy type, duration, exercises, rate), billing per
session (the therapy type's item, via "Get Items From") and the prepaid package (a Therapy Plan
Template with its linked item, billed once from the plan). Shifa adds what the Odoo suite had on
top: the pain score before and after each session, range of motion notes, the modalities used,
missed sessions, remaining sessions, progress and first / last pain on the plan, and the package
plans in "Get Items From > Healthcare Services" (Marley's own lookup there only finds submitted
plans, and a Therapy Plan is never submitted)."""

import frappe
from frappe import _
from frappe.utils import cint, flt, today


def validate_session(doc, method=None):
	for field in ("shifa_pain_before", "shifa_pain_after"):
		if not 0 <= cint(doc.get(field)) <= 10:
			frappe.throw(_("Pain scores are between 0 and 10."))


def plan_progress(doc, method=None):
	"""Therapy Plan validate: missed and remaining sessions, progress, and the pain at the first and
	the last session done."""
	total = cint(doc.total_sessions)
	completed = cint(doc.total_sessions_completed)
	doc.shifa_missed_sessions = len(doc.get("shifa_missed_session_log") or [])
	doc.shifa_remaining_sessions = max(total - completed, 0)
	doc.shifa_progress = flt(100.0 * completed / total, 1) if total else 0
	if doc.is_new():
		return
	sessions = frappe.get_all(
		"Therapy Session",
		filters={"therapy_plan": doc.name, "docstatus": 1},
		fields=["shifa_pain_before", "shifa_pain_after"],
		order_by="start_date asc, start_time asc, creation asc",
	)
	doc.shifa_first_pain = cint(sessions[0].shifa_pain_before) if sessions else 0
	doc.shifa_last_pain = cint(sessions[-1].shifa_pain_after) if sessions else 0


@frappe.whitelist()
def record_missed_session(therapy_plan: str, missed_date: str | None = None, therapy_type: str | None = None,
		reason: str | None = None) -> int:
	"""The patient did not come to a session: logged on the plan (the session stays to be done)."""
	plan = frappe.get_doc("Therapy Plan", therapy_plan)
	plan.check_permission("write")
	plan.append("shifa_missed_session_log", {"missed_date": missed_date or today(), "therapy_type": therapy_type, "reason": reason})
	plan.save()
	return plan.shifa_missed_sessions


def unbilled_therapy_packages(patient, company):
	"""Rows for "Get Items From > Healthcare Services": each plan made from a package template, billed
	once at the template item's price (its sessions are then not billed one by one)."""
	plan = frappe.qb.DocType("Therapy Plan")
	template = frappe.qb.DocType("Therapy Plan Template")
	rows = (
		frappe.qb.from_(plan)
		.join(template)
		.on(plan.therapy_plan_template == template.name)
		.select(plan.name, template.linked_item, template.total_amount)
		.where(
			(plan.patient == patient)
			& (plan.invoiced == 0)
			& (plan.docstatus < 2)
			& (plan.status != "Cancelled")
			& template.linked_item.isnotnull()
			& (template.linked_item != "")
			& ((plan.company == company) | plan.company.isnull() | (plan.company == ""))
		)
		.orderby(plan.start_date)
		.run(as_dict=True)
	)
	from shifa.surgery.charges import selling_rate

	return [
		{
			"service": row.linked_item,
			"reference_type": "Therapy Plan",
			"reference_name": row.name,
			"qty": 1,
			"rate": selling_rate(row.linked_item) or flt(row.total_amount),
		}
		for row in rows
	]
