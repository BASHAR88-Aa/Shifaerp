"""Central sterile services (CSSD): instrument sets with their contents, sterilizers with the daily
Bowie-Dick test, sterilization cycles with their physical parameters and chemical and biological
indicators, and the set's way round: received dirty, washed and packed, sterilized, issued to a ward
or theatre, returned. A positive biological indicator recalls every set of the cycle still on the
shelf and lists those already issued or used, for infection control.

The rules are the Odoo suite's (hospital_cssd)."""

import frappe
from frappe import _
from frappe.utils import add_days, getdate, today

from shifa.barcode import barcode_svg

DIRTY, PACKED, STERILE, ISSUED, EXPIRED, RECALLED = (
	"Received Dirty",
	"Washed and Packed",
	"Sterile",
	"Issued Out",
	"Sterility Expired",
	"Recalled",
)
BOWIE_DICK = "Bowie-Dick Test"
STEAM = "Steam Autoclave"
BI_FAIL = "Positive (Fail)"


def sterile_until(shelf_life_days, on=None):
	return add_days(getdate(on or today()), int(shelf_life_days or 0))


def expire_sterile_sets():
	"""Daily: sterile sets past their sterile-until date must be re-processed."""
	names = frappe.get_all("Instrument Set", filters={"status": STERILE, "sterile_until": ("<", today())}, pluck="name")
	for name in names:
		frappe.db.set_value("Instrument Set", name, "status", EXPIRED)
	return names


def recall_cycle(cycle):
	"""A positive biological indicator: every set sterilized in the cycle and still on the shelf is
	recalled; the sets already issued or used since are listed with where they went."""
	sets = frappe.get_all(
		"Instrument Set", filters={"last_cycle": cycle.name}, fields=["name", "set_name", "status"], order_by="name"
	)
	recalled = [s for s in sets if s.status == STERILE]
	for s in recalled:
		frappe.db.set_value("Instrument Set", s.name, "status", RECALLED)
	issues = frappe.get_all(
		"Instrument Set Issue",
		filters={"parenttype": "Instrument Set", "sterilization_cycle": cycle.name},
		fields=["parent", "issued_to", "issue_reference", "issued_on", "returned_on"],
		order_by="issued_on asc",
	)
	names = {s.name: s.set_name for s in sets}
	used = [
		"{} ({}) - {}{}".format(
			names.get(row.parent) or frappe.db.get_value("Instrument Set", row.parent, "set_name"),
			row.parent,
			", ".join(x for x in (row.issue_reference, row.issued_to) if x) or "-",
			" - " + _("returned") if row.returned_on else "",
		)
		for row in issues
	]
	lines = [_("Positive biological indicator: {0} sets recalled.").format(len(recalled))]
	if recalled:
		lines.append(_("Recalled: {0}").format(", ".join(f"{s.set_name} ({s.name})" for s in recalled)))
	if used:
		lines.append(_("Sets already issued or used (notify infection control): {0}").format("; ".join(used)))
	report = "\n".join(lines)
	cycle.db_set({"status": "Recalled", "recall_report": report})
	cycle.add_comment("Comment", report.replace("\n", "<br>"))
	frappe.get_doc(
		{
			"doctype": "ToDo",
			"allocated_to": frappe.session.user,
			"reference_type": "Sterilization Cycle",
			"reference_name": cycle.name,
			"description": _("Sterilization recall") + ": " + report,
			"priority": "High",
		}
	).insert(ignore_permissions=True)
	frappe.msgprint(report.replace("\n", "<br>"), title=_("Sterilization recall"), indicator="red")
	return report


def shifa_set_label(instrument_set):
	"""What the set label shows: the set, its barcode, the cycle and the use-before date."""
	s = frappe.db.get_value(
		"Instrument Set",
		instrument_set,
		["name", "set_name", "last_cycle", "sterilized_on", "sterile_until", "department", "instrument_count"],
		as_dict=True,
	)
	if not s:
		return frappe._dict()
	return frappe._dict(
		code=s.name,
		set_name=s.set_name,
		department=s.department or "",
		cycle=s.last_cycle or "",
		sterilized=frappe.format(s.sterilized_on, {"fieldtype": "Date"}) if s.sterilized_on else "",
		use_before=frappe.format(s.sterile_until, {"fieldtype": "Date"}) if s.sterile_until else "",
		count=s.instrument_count or 0,
		barcode=barcode_svg(s.name),
	)

