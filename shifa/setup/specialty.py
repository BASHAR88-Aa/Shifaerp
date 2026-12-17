"""Specialty clinics: obstetrics, paediatrics, vaccinations, dental, ophthalmology, physiotherapy
and haemodialysis.

Seeds the pregnancy risk factors, the developmental milestones, the vaccines and the Iraqi national
immunization schedule (EPI), the billing items of the paid vaccines, a head circumference on the
vital signs, and the antenatal card as the pregnancy's print format; the dental procedures with
their items and prices, the physiotherapy modalities and session, the physiotherapy fields on
Marley's therapy plan and session, the dialysis complications and session item, and the dental
estimate and glasses prescription print formats. Idempotent: a record the
hospital already has (or edited) is kept as it is."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from shifa.setup.clinical_documents import _default_print_format

ANTENATAL_PRINT_FORMAT = "Shifa Antenatal Card"
VACCINATION_CARD_PRINT_FORMAT = "Shifa Vaccination Card"
DENTAL_ESTIMATE_PRINT_FORMAT = "Shifa Dental Estimate"
GLASSES_PRINT_FORMAT = "Shifa Glasses Prescription"

RISK_FACTORS = [
	"السكري / سكري الحمل",
	"ارتفاع ضغط مزمن",
	"تسمم حمل سابق",
	"عملية قيصرية سابقة",
	"ولادة جنين ميت سابقاً",
	"إجهاض متكرر",
	"المشيمة المنزاحة",
	"فقر دم شديد",
	"أمراض القلب",
	"التمنيع ضد عامل Rh",
	"أمراض الغدة الدرقية",
	"حمل أطفال أنابيب",
]

# milestone, domain, usual age (months), refer if not achieved by (months)
MILESTONES = [
	("الابتسامة الاجتماعية", "Social / Emotional", 2, 3),
	("يثبّت رأسه", "Gross Motor", 3, 4),
	("يمد يده ويمسك الأشياء", "Fine Motor", 4, 6),
	("يضحك بصوت عالٍ", "Social / Emotional", 4, 6),
	("يتقلب", "Gross Motor", 5, 7),
	("يجلس دون مساعدة", "Gross Motor", 7, 9),
	("يناغي (با-با، دا-دا)", "Language", 7, 10),
	("القبضة الملقطية", "Fine Motor", 10, 12),
	("يقف مستنداً", "Gross Motor", 9, 12),
	("ينطق أول كلماته (ماما، بابا)", "Language", 12, 15),
	("يمشي وحده", "Gross Motor", 12, 18),
	("يشير لإظهار الاهتمام", "Social / Emotional", 12, 18),
	("يخربش بقلم تلوين", "Fine Motor", 15, 18),
	("يجمع كلمتين", "Language", 24, 30),
	("يركض جيداً", "Gross Motor", 24, 30),
	("يبني برجاً من 6 مكعبات", "Fine Motor", 24, 30),
	("يتكلم بجمل قصيرة", "Language", 36, 42),
	("يلعب مع الأطفال الآخرين", "Social / Emotional", 36, 48),
	("يقفز على قدم واحدة", "Gross Motor", 48, 54),
	("يرسم شخصاً من 3 أجزاء", "Fine Motor", 48, 60),
]
MILESTONE_SITS = MILESTONES[5][0]
MILESTONE_WALKS = MILESTONES[10][0]

# key -> (vaccine name, code, protects against, route, default site, supplement)
VACCINES = {
	"bcg": ("BCG (السل)", "BCG", "السل", "Intradermal", "Left Arm", 0),
	"hepb": ("التهاب الكبد B (جرعة الولادة)", "HepB", "التهاب الكبد B", "Intramuscular", "Right Thigh", 0),
	"opv": ("لقاح شلل الأطفال الفموي (OPV)", "OPV", "شلل الأطفال", "Oral", "Mouth", 0),
	"hexa": ("السداسي (DTaP-IPV-Hib-HepB)", "HEXA", "الخناق، الكزاز، السعال الديكي، شلل الأطفال، المستدمية النزلية ب، التهاب الكبد B", "Intramuscular", "Left Thigh", 0),
	"rota": ("الروتا", "ROTA", "الإسهال بفيروس الروتا", "Oral", "Mouth", 0),
	"pcv": ("المكورات الرئوية المقترن (PCV)", "PCV", "ذات الرئة والتهاب السحايا بالمكورات الرئوية", "Intramuscular", "Right Thigh", 0),
	"mmr": ("الحصبة المختلطة (MMR)", "MMR", "الحصبة، النكاف، الحصبة الألمانية", "Subcutaneous", "Right Arm", 0),
	"dtp": ("معزز الثلاثي (DTP)", "DTP", "الخناق، الكزاز، السعال الديكي", "Intramuscular", "Left Thigh", 0),
	"vita": ("فيتامين A", "VITA", "نقص فيتامين A", "Oral", "Mouth", 1),
	"td": ("Td (الكزاز-الخناق)", "Td", "الكزاز، الخناق", "Intramuscular", "Left Arm", 0),
	"flu": ("الإنفلونزا الموسمية", "FLU", "الإنفلونزا", "Intramuscular", "Left Arm", 0),
	"hepa": ("التهاب الكبد A", "HepA", "التهاب الكبد A", "Intramuscular", "Left Arm", 0),
	"mening": ("المكورات السحائية ACWY", "MenACWY", "التهاب السحايا بالمكورات (الحج والعمرة)", "Intramuscular", "Left Arm", 0),
}
# the vaccines the hospital charges for: key -> (billing item, price in dinars)
PAID_VACCINES = {"flu": ("لقاح الإنفلونزا", 25000), "hepa": ("لقاح التهاب الكبد A", 35000)}

SCHEDULE = "جدول التمنيع الوطني العراقي (EPI)"
SCHEDULE_NOTE = (
	"مبني على جدول التلقيح الروتيني لوزارة الصحة العراقية (السداسي والمكورات الرئوية والروتا بعمر 2 و4 و6 أشهر،"
	" والحصبة المختلطة بعمر 12 و18 شهراً). راجعه مع آخر تعميم لوزارة الصحة وعدّل الجرعات عند الحاجة."
)
SINGLE, BIRTH, ZERO = "جرعة واحدة", "جرعة الولادة", "الجرعة الصفرية"
FIRST, SECOND, THIRD = "الجرعة الأولى", "الجرعة الثانية", "الجرعة الثالثة"
BOOSTER_1, BOOSTER_2 = "الجرعة المعززة الأولى", "الجرعة المعززة الثانية"
# vaccine key, dose, age, unit
SCHEDULE_DOSES = [
	("bcg", SINGLE, 0, "Day"),
	("hepb", BIRTH, 0, "Day"),
	("opv", ZERO, 0, "Day"),
	("hexa", FIRST, 2, "Month"),
	("opv", FIRST, 2, "Month"),
	("rota", FIRST, 2, "Month"),
	("pcv", FIRST, 2, "Month"),
	("hexa", SECOND, 4, "Month"),
	("opv", SECOND, 4, "Month"),
	("rota", SECOND, 4, "Month"),
	("pcv", SECOND, 4, "Month"),
	("hexa", THIRD, 6, "Month"),
	("opv", THIRD, 6, "Month"),
	("rota", THIRD, 6, "Month"),
	("pcv", THIRD, 6, "Month"),
	("vita", FIRST, 9, "Month"),
	("mmr", FIRST, 12, "Month"),
	("mmr", SECOND, 18, "Month"),
	("dtp", BOOSTER_1, 18, "Month"),
	("opv", BOOSTER_1, 18, "Month"),
	("vita", SECOND, 18, "Month"),
	("dtp", BOOSTER_2, 4, "Year"),
	("opv", BOOSTER_2, 4, "Year"),
]

SPECIALTY_FIELDS = {
	"Vital Signs": [
		{
			"fieldname": "shifa_head_circumference",
			"fieldtype": "Float",
			"label": "Head Circumference (cm)",
			"insert_after": "bmi",
			"precision": "1",
			"non_negative": 1,
			"description": "For children: goes to the growth measurement with the weight and height",
		},
	],
}


# The Odoo suite's dental catalogue and Iraqi prices (dinars):
# procedure (also its billing item), code, price, what the tooth becomes on the chart
DENTAL_PROCEDURES = [
	("فحص الأسنان وتخطيطها", "D-EXAM", 10000, ""),
	("أشعة ذروية (Periapical)", "D-PA", 7500, ""),
	("أشعة بانورامية (OPG)", "D-OPG", 25000, ""),
	("تنظيف وتلميع الأسنان", "D-SCAL", 30000, ""),
	("حشوة تجميلية (كومبوزيت)", "D-COMP", 35000, "Filling"),
	("حشوة أملغم", "D-AMAL", 25000, "Filling"),
	("علاج عصب - سن أمامي", "D-RCT1", 100000, "Root Canal Treated"),
	("علاج عصب - ضرس طاحن", "D-RCT3", 150000, "Root Canal Treated"),
	("قلع بسيط", "D-EXT", 20000, "Missing"),
	("قلع جراحي (ضرس العقل)", "D-SEXT", 75000, "Missing"),
	("تاج خزف على معدن", "D-PFM", 125000, "Crown"),
	("تاج زركونيا", "D-ZIR", 250000, "Crown"),
	("زراعة سن", "D-IMP", 750000, "Implant"),
	("بتر لب (سن لبني)", "D-PULP", 40000, "Filling"),
	("سادّ الشقوق", "D-SEAL", 15000, ""),
	("تطبيق الفلورايد", "D-FLU", 15000, ""),
	("تبييض الأسنان (بالعيادة)", "D-WHT", 200000, ""),
	("طقم أسنان كامل (لكل فك)", "D-DEN", 350000, ""),
]
DENTAL_COMPOSITE = DENTAL_PROCEDURES[4][0]

PHYSIO_MODALITIES = [
	"تمارين علاجية",
	"علاج يدوي / تحريك المفاصل",
	"تحفيز كهربائي (TENS)",
	"الموجات فوق الصوتية العلاجية",
	"كمادات حارة / أشعة تحت الحمراء",
	"العلاج بالتبريد",
	"الشد (Traction)",
	"الموجات التصادمية (Shockwave)",
	"العلاج بالليزر",
	"تدريب المشي",
	"العلاج الطبيعي التنفسي",
]
# Marley therapy type of one physiotherapy session, billed per session (the Odoo price)
PHYSIO_SESSION = ("جلسة علاج طبيعي", 15000)

DIALYSIS_COMPLICATIONS = [
	"هبوط الضغط",
	"تشنج العضلات",
	"غثيان / تقيؤ",
	"صداع",
	"ألم الصدر",
	"حمى / قشعريرة",
	"تخثر الدائرة",
	"مشكلة بالوصلة / ضعف الجريان",
	"نزف من الوصلة",
]
DIALYSIS_ITEM = ("جلسة غسل الكلى", 100000)

PHYSIO_FIELDS = {
	"Therapy Session": [
		{
			"fieldname": "shifa_physio_section",
			"fieldtype": "Section Break",
			"label": "Physiotherapy Assessment",
			"insert_after": "exercises",
		},
		{"fieldname": "shifa_pain_before", "fieldtype": "Int", "label": "Pain Before (0-10)", "insert_after": "shifa_physio_section"},
		{"fieldname": "shifa_pain_after", "fieldtype": "Int", "label": "Pain After (0-10)", "insert_after": "shifa_pain_before"},
		{"fieldname": "shifa_physio_column", "fieldtype": "Column Break", "insert_after": "shifa_pain_after"},
		{
			"fieldname": "shifa_modalities",
			"fieldtype": "Table MultiSelect",
			"label": "Modalities",
			"options": "Therapy Session Modality",
			"insert_after": "shifa_physio_column",
		},
		{"fieldname": "shifa_range_of_motion", "fieldtype": "Small Text", "label": "Range of Motion", "insert_after": "shifa_modalities"},
		{"fieldname": "shifa_session_notes", "fieldtype": "Small Text", "label": "Therapist Notes", "insert_after": "shifa_range_of_motion"},
	],
	"Therapy Plan": [
		{
			"fieldname": "shifa_progress_section",
			"fieldtype": "Section Break",
			"label": "Physiotherapy Progress",
			"insert_after": "therapy_plan_details",
		},
		{"fieldname": "shifa_remaining_sessions", "fieldtype": "Int", "label": "Remaining Sessions", "read_only": 1, "insert_after": "shifa_progress_section"},
		{"fieldname": "shifa_missed_sessions", "fieldtype": "Int", "label": "Missed Sessions", "read_only": 1, "insert_after": "shifa_remaining_sessions"},
		{"fieldname": "shifa_progress", "fieldtype": "Percent", "label": "Progress", "read_only": 1, "insert_after": "shifa_missed_sessions"},
		{"fieldname": "shifa_progress_column", "fieldtype": "Column Break", "insert_after": "shifa_progress"},
		{"fieldname": "shifa_first_pain", "fieldtype": "Int", "label": "Pain at First Session", "read_only": 1, "insert_after": "shifa_progress_column"},
		{"fieldname": "shifa_last_pain", "fieldtype": "Int", "label": "Pain at Last Session", "read_only": 1, "insert_after": "shifa_first_pain"},
		{
			"fieldname": "shifa_missed_session_log",
			"fieldtype": "Table",
			"label": "Missed Session Log",
			"options": "Missed Therapy Session",
			"insert_after": "shifa_last_pain",
		},
	],
}


def setup_specialty_clinics():
	if not frappe.db.exists("DocType", "Pregnancy"):
		return
	if frappe.db.exists("DocType", "Vital Signs"):
		create_custom_fields(SPECIALTY_FIELDS, ignore_validate=True, update=True)
	setup_risk_factors()
	setup_milestones()
	setup_vaccines()
	setup_schedule()
	setup_vaccine_items()
	_default_print_format("Pregnancy", ANTENATAL_PRINT_FORMAT)
	setup_dental_ophthalmology_physio_dialysis()


def setup_dental_ophthalmology_physio_dialysis():
	"""Phase 3B: dental, ophthalmology, physiotherapy (on Marley's therapy plan) and dialysis."""
	if not frappe.db.exists("DocType", "Dental Procedure"):
		return
	if frappe.db.exists("DocType", "Therapy Session"):
		create_custom_fields(PHYSIO_FIELDS, ignore_validate=True, update=True)
	for name in PHYSIO_MODALITIES:
		if not frappe.db.exists("Physiotherapy Modality", name):
			frappe.get_doc({"doctype": "Physiotherapy Modality", "modality_name": name}).insert(ignore_permissions=True)
	for name in DIALYSIS_COMPLICATIONS:
		if not frappe.db.exists("Dialysis Complication", name):
			frappe.get_doc({"doctype": "Dialysis Complication", "complication": name}).insert(ignore_permissions=True)
	uom = _service_uom()
	for sequence, (name, code, price, result) in enumerate(DENTAL_PROCEDURES):
		item = ensure_service_item(name, price, uom) if uom else None
		if not frappe.db.exists("Dental Procedure", name):
			frappe.get_doc(
				{
					"doctype": "Dental Procedure",
					"procedure_name": name,
					"code": code,
					"item": item,
					"result_condition": result,
					"sequence": sequence,
				}
			).insert(ignore_permissions=True)
		elif item and not frappe.db.get_value("Dental Procedure", name, "item"):
			frappe.db.set_value("Dental Procedure", name, "item", item, update_modified=False)
	if uom:
		item = ensure_service_item(DIALYSIS_ITEM[0], DIALYSIS_ITEM[1], uom)
		if not frappe.db.get_single_value("Shifa Settings", "dialysis_item"):
			frappe.db.set_single_value("Shifa Settings", "dialysis_item", item)
		setup_physio_session(uom)
	_default_print_format("Dental Treatment Plan", DENTAL_ESTIMATE_PRINT_FORMAT)
	_default_print_format("Eye Examination", GLASSES_PRINT_FORMAT)


def _service_uom():
	if not frappe.db.exists("Item Group", "Services"):
		return None
	return "Nos" if frappe.db.exists("UOM", "Nos") else frappe.db.get_value("UOM", {}, "name")


def setup_physio_session(uom):
	"""Marley's therapy type for a physiotherapy session: Marley creates its billing item and price."""
	name, rate = PHYSIO_SESSION
	if frappe.db.exists("Therapy Type", name) or frappe.db.exists("Item", name):
		return
	frappe.get_doc(
		{
			"doctype": "Therapy Type",
			"therapy_type": name,
			"item_code": name,
			"item_name": name,
			"item_group": "Services",
			"is_billable": 1,
			"rate": rate,
			"default_duration": 45,
			"description": name,
		}
	).insert(ignore_permissions=True)


def setup_risk_factors():
	for name in RISK_FACTORS:
		if not frappe.db.exists("Pregnancy Risk Factor", name):
			frappe.get_doc({"doctype": "Pregnancy Risk Factor", "risk_factor": name}).insert(ignore_permissions=True)


def setup_milestones():
	for sequence, (name, domain, expected, alert) in enumerate(MILESTONES):
		if not frappe.db.exists("Developmental Milestone", name):
			frappe.get_doc(
				{
					"doctype": "Developmental Milestone",
					"milestone": name,
					"domain": domain,
					"expected_month": expected,
					"alert_month": alert,
					"sequence": sequence,
				}
			).insert(ignore_permissions=True)


def setup_vaccines():
	for sequence, (name, code, diseases, route, site, supplement) in enumerate(VACCINES.values()):
		if not frappe.db.exists("Vaccine", name):
			frappe.get_doc(
				{
					"doctype": "Vaccine",
					"vaccine_name": name,
					"code": code,
					"diseases": diseases,
					"route": route,
					"default_site": site,
					"is_supplement": supplement,
					"sequence": sequence,
				}
			).insert(ignore_permissions=True)


def setup_schedule():
	if frappe.db.exists("Immunization Schedule", SCHEDULE):
		return
	frappe.get_doc(
		{
			"doctype": "Immunization Schedule",
			"schedule_name": SCHEDULE,
			"is_default": 0 if frappe.db.exists("Immunization Schedule", {"is_default": 1}) else 1,
			"note": SCHEDULE_NOTE,
			"doses": [
				{"vaccine": VACCINES[key][0], "dose_label": dose, "age_value": age, "age_unit": unit}
				for key, dose, age, unit in SCHEDULE_DOSES
			],
		}
	).insert(ignore_permissions=True)


def setup_vaccine_items():
	"""The billing items of the paid vaccines, with their price on the selling price list. Needs the
	item groups and UOMs the ERPNext setup wizard creates."""
	if not frappe.db.exists("Item Group", "Services"):
		return
	uom = "Nos" if frappe.db.exists("UOM", "Nos") else frappe.db.get_value("UOM", {}, "name")
	if not uom:
		return
	for key, (item_code, price) in PAID_VACCINES.items():
		ensure_service_item(item_code, price, uom)
		vaccine = VACCINES[key][0]
		if frappe.db.exists("Vaccine", vaccine) and not frappe.db.get_value("Vaccine", vaccine, "item"):
			frappe.db.set_value("Vaccine", vaccine, "item", item_code, update_modified=False)


def ensure_service_item(item_code, price, uom, item_group="Services"):
	"""A non-stock sales item with its price on the standard selling price list, unless the hospital
	already has it (its price is then kept)."""
	if frappe.db.exists("Item", item_code):
		return item_code
	frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": item_code,
			"item_name": item_code,
			"item_group": item_group,
			"stock_uom": uom,
			"is_stock_item": 0,
			"is_sales_item": 1,
		}
	).insert(ignore_permissions=True)
	price_list = frappe.db.get_single_value("Selling Settings", "selling_price_list")
	if price and price_list and frappe.db.exists("Price List", price_list):
		frappe.get_doc(
			{"doctype": "Item Price", "item_code": item_code, "price_list": price_list, "price_list_rate": price}
		).insert(ignore_permissions=True)
	return item_code
