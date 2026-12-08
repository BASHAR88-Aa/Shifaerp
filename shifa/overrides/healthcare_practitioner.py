"""A practitioner's login must be a real doctor's account.

Linking a practitioner to Administrator (or any account without the Physician role) put that
account's own records under the doctor and gave the doctor's restriction to the wrong person.
"""

import frappe
from frappe import _

DOCTOR_ROLE = "Physician"


def validate(doc, method=None):
	if not doc.user_id:
		return
	if doc.user_id in ("Administrator", "Guest"):
		frappe.throw(_("A doctor's record cannot be linked to the {0} account").format(doc.user_id))
	if DOCTOR_ROLE not in frappe.get_roles(doc.user_id):
		frappe.throw(
			_("User {0} is not a doctor. Give them the doctor job first, then link them here.").format(doc.user_id)
		)
