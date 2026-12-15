"""A demo hospital in one click, for showing Shifa to a customer.

Fills a new site with what a visitor expects to see on the first screen: doctors with their
clinics, staff logins for each job, wards and an operating room with prices, medicines in the
pharmacy, and today's work: patients waiting for each doctor, one with the doctor, finished
visits, a patient in the ward and one in the emergency room.

It is meant for a demo site only, so it refuses a site that already has patients."""

import random

import frappe
from frappe import _
from frappe.utils import add_days, add_to_date, now_datetime, nowdate

from shifa.inpatient.ward import _root_service_unit, create_ward
from shifa.setup.emergency import ED_BED_ITEM, EMERGENCY_ITEM
from shifa.setup.inpatient import UNIT_TYPES
from shifa.setup.outpatient import APPOINTMENT_TYPES, CONSULTATION_ITEM
from shifa.setup.stores import PHARMACY

SCHEDULE = "دوام العيادة"

DEPARTMENTS = ["الباطنية", "الجراحة العامة", "طب الأطفال", "النسائية والتوليد", "الطوارئ", "التخدير"]

# key, name, department, consultation fee, login
DOCTORS = [
	("internist", "أحمد الربيعي", "الباطنية", 25000, "dr.ahmed"),
	("surgeon", "علي الجبوري", "الجراحة العامة", 35000, "dr.ali"),
	("paediatrician", "مريم السعدي", "طب الأطفال", 25000, "dr.maryam"),
	("gynaecologist", "هدى الخفاجي", "النسائية والتوليد", 30000, "dr.huda"),
	("emergency", "سارة الكعبي", "الطوارئ", 15000, "dr.sara"),
	("anaesthetist", "حسن العبيدي", "التخدير", 50000, None),
]

# full name, username, job (Role Profile)
STAFF = [
	("رنا الاستقبال", "reception", "موظف استقبال"),
	("مصطفى الكاشير", "cashier", "كاشير"),
	("زينب الممرضة", "nurse", "ممرض"),
	("كرار المختبر", "lab", "مسؤول المختبر"),
	("حيدر الصيدلاني", "pharmacist", "صيدلاني"),
	("نور الأشعة", "radiology", "فني أشعة"),
	("مدير المستشفى", "manager", "مدير المستشفى"),
]

PRICES = {
	CONSULTATION_ITEM: 25000,
	EMERGENCY_ITEM: 15000,
	ED_BED_ITEM: 20000,
	UNIT_TYPES[0][1]: 75000,  # general ward / day
	UNIT_TYPES[1][1]: 150000,  # private room / day
	UNIT_TYPES[2][1]: 300000,  # VIP suite / day
	UNIT_TYPES[3][1]: 250000,  # ICU / day
	UNIT_TYPES[4][1]: 300000,  # operating room
}

MALE = ["محمد", "علي", "حسين", "عباس", "مصطفى", "كرار", "حيدر", "يوسف", "أحمد", "جعفر", "سجاد", "عمر"]
FEMALE = ["فاطمة", "زهراء", "مريم", "نور", "زينب", "رقية", "سارة", "هدى", "آية", "دعاء", "بنين", "شهد"]
FAMILY = ["الموسوي", "الحسيني", "الجبوري", "العبيدي", "الربيعي", "التميمي", "الساعدي", "الكعبي", "الخفاجي", "الزبيدي", "الشمري", "الدليمي"]

MEDICINE_STOCK = 200
MEDICINE_PRICE = 3000
MEDICINES_STOCKED = 40


@frappe.whitelist()
def start_demo() -> None:
	"""Shifa Settings > Load Demo Hospital. It takes a few minutes, so it runs in the background
	and tells the user when it is done, with the staff logins it made."""
	frappe.only_for("System Manager")
	check_demo_site()
	frappe.enqueue(
		"shifa.setup.demo.load_demo_for", user=frappe.session.user, queue="long", timeout=1800, job_id="shifa_demo", deduplicate=True
	)


def load_demo_for(user):
	try:
		logins = load_demo()
	except Exception:
		frappe.db.rollback()
		frappe.log_error("Shifa demo data")
		frappe.publish_realtime("shifa_demo_loaded", {"error": frappe.get_traceback()[-600:]}, user=user)
		return
	frappe.publish_realtime("shifa_demo_loaded", {"logins": logins}, user=user)


def check_demo_site():
	if frappe.db.count("Patient"):
		frappe.throw(
			_("This site already has patients. Demo data is for a separate demo site, so it was not loaded."),
			title=_("Not a Demo Site"),
		)
	if not frappe.defaults.get_global_default("company") and not frappe.db.get_value("Company", {}, "name"):
		frappe.throw(_("Finish the setup wizard first."))


def load_demo():
	"""Returns the staff logins made, with their first password."""
	check_demo_site()
	company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")

	from shifa.setup.starter_pack import load as load_starter_pack

	random.seed(company)
	load_starter_pack()
	set_prices()
	doctors = make_doctors(company)
	logins = make_logins(doctors)
	beds = make_wards(company)
	stock_pharmacy(company)
	today_at_the_clinic(company, doctors)
	in_the_ward(company, doctors, beds)
	in_the_emergency_room(company, doctors)
	frappe.db.commit()
	return logins


def set_price(item_code, rate):
	if not frappe.db.exists("Item", item_code):
		return
	price_list = frappe.db.get_single_value("Selling Settings", "selling_price_list") or "Standard Selling"
	price = frappe.db.get_value("Item Price", {"item_code": item_code, "price_list": price_list})
	if price:
		frappe.db.set_value("Item Price", price, "price_list_rate", rate)
	else:
		frappe.get_doc(
			{"doctype": "Item Price", "item_code": item_code, "price_list": price_list, "price_list_rate": rate}
		).insert(ignore_permissions=True)


def set_prices():
	for item_code, rate in PRICES.items():
		set_price(item_code, rate)


def make_doctors(company):
	if not frappe.db.exists("Practitioner Schedule", SCHEDULE):
		frappe.get_doc(
			{
				"doctype": "Practitioner Schedule",
				"schedule_name": SCHEDULE,
				"time_slots": [
					{"day": day, "from_time": "08:00:00", "to_time": "20:00:00"}
					for day in ("Saturday", "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday")
				],
			}
		).insert(ignore_permissions=True)

	doctors = {}
	for key, full_name, department, fee, _login in DOCTORS:
		if not frappe.db.exists("Medical Department", department):
			frappe.get_doc({"doctype": "Medical Department", "department": department}).insert(ignore_permissions=True)
		first_name, _sep, last_name = full_name.partition(" ")
		doctor = frappe.get_doc(
			{
				"doctype": "Healthcare Practitioner",
				"first_name": first_name,
				"last_name": last_name,
				"department": department,
				"status": "Active",
				"op_consulting_charge_item": CONSULTATION_ITEM,
				"op_consulting_charge": fee,
				"inpatient_visit_charge_item": CONSULTATION_ITEM,
				"inpatient_visit_charge": fee,
				"practitioner_schedules": [{"schedule": SCHEDULE}],
			}
		).insert(ignore_permissions=True)
		doctors[key] = doctor.name
	return doctors


def make_logins(doctors):
	from shifa.setup.staff import create_staff_user

	logins = []
	accounts = [(name, login, "طبيب", doctors[key]) for key, name, _d, _f, login in DOCTORS if login]
	accounts += [(name, login, job, None) for name, login, job in STAFF]
	for full_name, username, job, practitioner in accounts:
		if frappe.db.exists("User", {"username": username}) or not frappe.db.exists("Role Profile", job):
			continue
		result = create_staff_user(full_name, username, job, None, practitioner)
		logins.append({"name": full_name, "job": job, "username": username, "password": result["password"]})
	return logins


def make_wards(company):
	general, private = UNIT_TYPES[0][0], UNIT_TYPES[1][0]
	beds = create_ward("ردهة الباطنية", general, 8, company)["beds"]
	create_ward("الغرف الخاصة", private, 4, company)
	frappe.get_doc(
		{
			"doctype": "Healthcare Service Unit",
			"healthcare_service_unit_name": "صالة العمليات 1",
			"is_group": 0,
			"parent_healthcare_service_unit": _root_service_unit(company),
			"service_unit_type": UNIT_TYPES[4][0],
			"company": company,
		}
	).insert(ignore_permissions=True)
	return beds


def stock_pharmacy(company):
	"""The first medicines of the starter pack, in the pharmacy with a price and a year to expiry."""
	abbr = frappe.get_cached_value("Company", company, "abbr")
	pharmacy = f"{PHARMACY} - {abbr}"
	if not frappe.db.exists("Warehouse", pharmacy):
		return
	items = frappe.get_all(
		"Item",
		filters={"item_group": "Drug", "is_stock_item": 1, "disabled": 0},
		fields=["name", "has_batch_no"],
		order_by="creation asc",
		limit=MEDICINES_STOCKED,
	)
	if not items:
		return
	receipt = frappe.new_doc("Stock Entry")
	receipt.stock_entry_type = "Material Receipt"
	receipt.company = company
	for item in items:
		set_price(item.name, MEDICINE_PRICE)
		row = {"item_code": item.name, "qty": MEDICINE_STOCK, "t_warehouse": pharmacy, "basic_rate": MEDICINE_PRICE / 2}
		if item.has_batch_no:
			batch = frappe.get_doc(
				{
					"doctype": "Batch",
					"item": item.name,
					"batch_id": f"DEMO-{frappe.generate_hash(length=8)}",
					"expiry_date": add_days(nowdate(), 365),
				}
			).insert(ignore_permissions=True)
			row.update({"batch_no": batch.name, "use_serial_batch_fields": 1})
		receipt.append("items", row)
	receipt.insert(ignore_permissions=True)
	receipt.submit()


def make_patient(sex=None, ages=(18, 75)):
	sex = sex or random.choice(("Male", "Female"))
	first = random.choice(MALE if sex == "Male" else FEMALE)
	father = random.choice(MALE)
	return frappe.get_doc(
		{
			"doctype": "Patient",
			"first_name": first,
			"middle_name": father,
			"last_name": random.choice(FAMILY),
			"sex": sex,
			"dob": add_days(nowdate(), -random.randint(ages[0] * 365, ages[1] * 365)),
			"mobile": "07" + random.choice("789") + str(random.randint(10000000, 99999999)),
		}
	).insert(ignore_permissions=True)


def book(company, doctor, patient, time):
	appointment = frappe.get_doc(
		{
			"doctype": "Patient Appointment",
			"patient": patient.name,
			"practitioner": doctor,
			"appointment_type": APPOINTMENT_TYPES[0][0],
			"appointment_date": nowdate(),
			"appointment_time": time,
			"duration": 15,
			"company": company,
		}
	)
	appointment.flags.ignore_mandatory = True
	appointment.insert(ignore_permissions=True)
	return appointment


def check_in_and_pay(company, appointment):
	from shifa.accounts.fees import make_fee_invoice
	from shifa.accounts.payments import receive_payment

	appointment.reload()
	appointment.status = "Checked In"
	appointment.save(ignore_permissions=True)
	invoice = frappe.get_doc("Sales Invoice", make_fee_invoice(appointment.name))
	invoice.submit()
	if invoice.grand_total:
		receive_payment(appointment.patient, invoice.grand_total, company, "Cash", sales_invoice=invoice.name)


def open_visit(company, appointment, submit=False):
	encounter = frappe.get_doc(
		{
			"doctype": "Patient Encounter",
			"patient": appointment.patient,
			"practitioner": appointment.practitioner,
			"appointment": appointment.name,
			"appointment_type": appointment.appointment_type,
			"encounter_date": nowdate(),
			"company": company,
			"encounter_comment": "مراجعة عامة، الحالة مستقرة" if submit else "",
		}
	)
	encounter.flags.ignore_mandatory = True
	encounter.insert(ignore_permissions=True)
	if submit:
		encounter.submit()
	return encounter


def today_at_the_clinic(company, doctors):
	"""Each clinic doctor: two visits done, one patient with the doctor, a few waiting, and a
	few booked for later today."""
	for key in ("internist", "surgeon", "paediatrician", "gynaecologist"):
		doctor = doctors[key]
		sex = "Female" if key == "gynaecologist" else None
		ages = (1, 12) if key == "paediatrician" else (18, 75)
		times = [f"{9 + i // 4:02d}:{(i % 4) * 15:02d}:00" for i in range(11)]
		for i, time in enumerate(times):
			appointment = book(company, doctor, make_patient(sex, ages), time)
			if i < 7:
				check_in_and_pay(company, appointment)
			if i < 2:
				open_visit(company, appointment, submit=True)
			elif i == 2:
				open_visit(company, appointment)


def in_the_ward(company, doctors, beds):
	for bed in beds[:3]:
		patient = make_patient()
		record = frappe.get_doc(
			{
				"doctype": "Inpatient Record",
				"patient": patient.name,
				"company": company,
				"scheduled_date": nowdate(),
				"primary_practitioner": doctors["internist"],
				"expected_length_of_stay": 3,
			}
		).insert(ignore_permissions=True)
		record.admit(bed, add_to_date(now_datetime(), days=-random.randint(0, 2), hours=-2))


def in_the_emergency_room(company, doctors):
	if not frappe.db.exists("DocType", "Emergency Record"):
		return
	for complaint, mode, sex in (
		("ألم شديد في البطن منذ ساعتين", "Walk-in", "Female"),
		("حادث سير، كسر محتمل بالساق", "Ambulance", "Male"),
	):
		patient = make_patient(sex)
		frappe.get_doc(
			{
				"doctype": "Emergency Record",
				"company": company,
				"patient": patient.name,
				"arrival_datetime": add_to_date(now_datetime(), minutes=-random.randint(10, 90)),
				"arrival_mode": mode,
				"gender": sex,
				"chief_complaint": complaint,
				"attending_practitioner": doctors["emergency"],
			}
		).insert(ignore_permissions=True)
