"""Blood bank: donors and their eligibility, donations screened for transfusion-transmitted infections
and separated into components, blood units with their shelf life, units received from the National
Blood Transfusion Centre, and blood requests served with ABO/Rh compatible units (the patient's own
group first, then the earliest expiry), crossmatched, issued and transfused.

The rules are the Odoo suite's (hospital_blood_bank): 90 days between donations for men and 120 for
women, 50 kg and Hb 12.5 g/dL at least, the shelf lives and default volumes below, and the
compatibility tables of red cells and plasma."""

import frappe
from frappe import _
from frappe.utils import add_days, date_diff, getdate, today

GROUPS = ["A Positive", "A Negative", "AB Positive", "AB Negative", "B Positive", "B Negative", "O Positive", "O Negative"]
WHOLE, PRBC, FFP, PLATELETS, CRYO = "Whole Blood", "Packed Red Cells", "Fresh Frozen Plasma", "Platelets", "Cryoprecipitate"
COMPONENTS = [WHOLE, PRBC, FFP, PLATELETS, CRYO]
SHELF_LIFE_DAYS = {WHOLE: 35, PRBC: 42, FFP: 365, PLATELETS: 5, CRYO: 365}
DEFAULT_VOLUME = {WHOLE: 450, PRBC: 280, FFP: 220, PLATELETS: 50, CRYO: 15}
# Shifa Settings field of each component's billing item
COMPONENT_ITEM_FIELD = {
	WHOLE: "blood_whole_item",
	PRBC: "blood_prbc_item",
	FFP: "blood_ffp_item",
	PLATELETS: "blood_platelets_item",
	CRYO: "blood_cryo_item",
}
SCREENING_FIELDS = ("hiv_result", "hbv_result", "hcv_result", "syphilis_result", "malaria_result")
REACTIVE, PENDING = "Reactive", "Pending"
MIN_WEIGHT = 50
MIN_HAEMOGLOBIN = 12.5
DONATION_INTERVAL = {"Male": 90, "Female": 120}
DONOR_AGE = (18, 65)
IN_STOCK = ("Quarantine", "Available", "Reserved")
EMERGENCY = "Emergency (uncrossmatched)"

RED_CELL_DONORS = {"O": {"O"}, "A": {"A", "O"}, "B": {"B", "O"}, "AB": {"A", "B", "AB", "O"}}
PLASMA_DONORS = {"O": {"O", "A", "B", "AB"}, "A": {"A", "AB"}, "B": {"B", "AB"}, "AB": {"AB"}}


def split_group(group):
	"""("A", "+") for "A Positive"."""
	abo, _sep, rh = (group or "").partition(" ")
	return abo, "+" if rh == "Positive" else "-"


def is_compatible(recipient, donor, component):
	"""Whether a donor unit may be given to the recipient, as the Odoo suite decides it: whole blood
	only of the same ABO group; red cells and platelets by the red cell table; plasma and
	cryoprecipitate by the plasma table, without regard to Rh. An Rh negative recipient gets only Rh
	negative red cells, whole blood or platelets."""
	if not recipient or not donor:
		return False
	r_abo, r_rh = split_group(recipient)
	d_abo, d_rh = split_group(donor)
	rh_ok = r_rh == "+" or d_rh == "-"
	if component == WHOLE:
		return r_abo == d_abo and rh_ok
	if component == PRBC:
		return d_abo in RED_CELL_DONORS.get(r_abo, ()) and rh_ok
	if component == PLATELETS:
		return d_abo in PLASMA_DONORS.get(r_abo, ()) and rh_ok
	return d_abo in PLASMA_DONORS.get(r_abo, ())


def expiry_date(collection_date, component):
	return add_days(getdate(collection_date), SHELF_LIFE_DAYS[component]) if collection_date and component else None


def next_eligible_date(last_donation, gender):
	return add_days(getdate(last_donation), DONATION_INTERVAL.get(gender, 90)) if last_donation else None


def ineligibility(donor, on=None):
	"""Why a donor cannot give blood on a day (today by default), or None."""
	on = getdate(on or today())
	if donor.permanently_deferred:
		return _("Permanently deferred: {0}").format(donor.deferral_reason or "")
	if donor.deferred_until and getdate(donor.deferred_until) > on:
		return _("Deferred until {0}: {1}").format(frappe.format(donor.deferred_until, {"fieldtype": "Date"}), donor.deferral_reason or "")
	if donor.next_eligible_date and getdate(donor.next_eligible_date) > on:
		return _("Last donation on {0}; can donate again from {1}").format(
			frappe.format(donor.last_donation_date, {"fieldtype": "Date"}),
			frappe.format(donor.next_eligible_date, {"fieldtype": "Date"}),
		)
	if donor.date_of_birth:
		age = date_diff(on, donor.date_of_birth) / 365.25
		if not DONOR_AGE[0] <= age <= DONOR_AGE[1]:
			return _("Donors must be 18 to 65 years old")
	return None


def compatible_units(recipient, component, company=None, exclude=()):
	"""Available, unexpired units a recipient may receive: the patient's own group first, then the
	compatible groups, each by the earliest expiry."""
	filters = {"status": "Available", "component": component, "expiry_date": (">=", today())}
	if company:
		filters["company"] = ("in", [company, "", None])
	units = frappe.get_all(
		"Blood Unit", filters=filters, fields=["name", "blood_group", "expiry_date"], order_by="expiry_date asc, creation asc"
	)
	units = [u for u in units if u.name not in exclude]
	same = [u for u in units if u.blood_group == recipient]
	other = [u for u in units if u.blood_group != recipient and is_compatible(recipient, u.blood_group, component)]
	return same + other


def expire_outdated_units():
	"""Daily: units in stock past their expiry date are expired (reserved ones leave their request)."""
	names = frappe.get_all(
		"Blood Unit", filters={"status": ("in", IN_STOCK), "expiry_date": ("<", today())}, pluck="name"
	)
	for name in names:
		frappe.db.set_value(
			"Blood Unit", name, {"status": "Expired", "blood_request": None, "patient": None, "patient_name": None}
		)
	return names


def signed_transfusion_consent(patient):
	return frappe.db.get_value(
		"Patient Consent",
		{"patient": patient, "consent_type": "Blood Transfusion", "status": "Signed", "docstatus": 1},
		"name",
		order_by="signed_on desc",
	)


def item_of(component):
	return frappe.db.get_single_value("Shifa Settings", COMPONENT_ITEM_FIELD[component])


def unbilled_blood(patient, company):
	"""Rows for "Get Items From > Healthcare Services": each issued or transfused unit, by its
	component's item, and each crossmatched unit (crossmatch test)."""
	from shifa.surgery.charges import selling_rate

	rows = []
	units = frappe.get_all(
		"Blood Unit",
		filters={"patient": patient, "status": ("in", ("Issued Out", "Transfused")), "invoiced": 0},
		fields=["name", "component", "blood_request"],
		order_by="issued_on asc",
	)
	for unit in units:
		if company and frappe.db.get_value("Blood Request", unit.blood_request, "company") not in (company, None, ""):
			continue
		item = item_of(unit.component)
		if item:
			rows.append({"service": item, "reference_type": "Blood Unit", "reference_name": unit.name, "qty": 1, "rate": selling_rate(item)})
	crossmatch_item = frappe.db.get_single_value("Shifa Settings", "crossmatch_item")
	if crossmatch_item:
		request = frappe.qb.DocType("Blood Request")
		line = frappe.qb.DocType("Blood Crossmatch")
		query = (
			frappe.qb.from_(line)
			.join(request)
			.on(line.parent == request.name)
			.select(line.name)
			.where(
				(line.parenttype == "Blood Request")
				& (request.patient == patient)
				& (line.result != PENDING)
				& (line.invoiced == 0)
				& (request.status != "Cancelled")
			)
			.orderby(line.tested_on)
		)
		if company:
			query = query.where(request.company == company)
		rate = selling_rate(crossmatch_item)
		for row in query.run(as_dict=True):
			rows.append(
				{"service": crossmatch_item, "reference_type": "Blood Crossmatch", "reference_name": row.name, "qty": 1, "rate": rate}
			)
	return rows


@frappe.whitelist()
def new_request(inpatient_record: str | None = None, emergency_record: str | None = None) -> dict:
	"""The values of a new blood request from an admission or an emergency visit."""
	frappe.has_permission("Blood Request", "create", throw=True)
	values = {}
	if inpatient_record:
		record = frappe.db.get_value(
			"Inpatient Record", inpatient_record, ["patient", "primary_practitioner", "company"], as_dict=True
		)
		values = {"inpatient_record": inpatient_record, "patient": record.patient, "practitioner": record.primary_practitioner, "company": record.company}
	elif emergency_record:
		record = frappe.db.get_value(
			"Emergency Record", emergency_record, ["patient", "attending_practitioner", "company"], as_dict=True
		)
		values = {"emergency_record": emergency_record, "patient": record.patient, "practitioner": record.attending_practitioner, "company": record.company}
	return values


def stock_summary(company=None):
	"""{(group, component): available units} for the stock report."""
	filters = {"status": "Available", "expiry_date": (">=", today())}
	if company:
		filters["company"] = ("in", [company, "", None])
	counts = {}
	for unit in frappe.get_all("Blood Unit", filters=filters, fields=["blood_group", "component"]):
		key = (unit.blood_group, unit.component)
		counts[key] = counts.get(key, 0) + 1
	return counts

