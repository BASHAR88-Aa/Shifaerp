"""Support services: blood bank, CSSD, kitchen and ambulance.

Seeds the Odoo suite's diet types and the billing items with its Iraqi prices: the blood components
and the crossmatch test, the companion meal, and the ambulance trips by type and per kilometre, set
in Shifa Settings; and the diet fields on the Inpatient Record. Idempotent: a record the hospital
already has (or edited) is kept as it is, and an item already chosen in Shifa Settings stays."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from shifa.setup.clinical_documents import _default_print_format
from shifa.setup.specialty import _service_uom, ensure_service_item

INSTRUMENT_SET_LABEL = "Shifa Instrument Set Label"
MEAL_SHEET_PRINT_FORMAT = "Shifa Meal Sheet"

# Shifa Settings field -> (item, price in dinars)
SUPPORT_ITEMS = {
	"blood_whole_item": ("وحدة دم كامل", 50000),
	"blood_prbc_item": ("وحدة كريات حمراء مركزة", 60000),
	"blood_ffp_item": ("وحدة بلازما طازجة مجمدة", 40000),
	"blood_platelets_item": ("وحدة صفائح دموية", 50000),
	"blood_cryo_item": ("وحدة راسب بردي", 40000),
	"crossmatch_item": ("فحص توافق الدم", 15000),
	"companion_meal_item": ("وجبة مرافق", 5000),
	"ambulance_bls_item": ("رحلة إسعاف - BLS", 25000),
	"ambulance_als_item": ("رحلة إسعاف - ALS", 50000),
	"ambulance_transport_item": ("رحلة نقل مريض", 15000),
	"ambulance_km_item": ("مسافة الإسعاف (لكل كم)", 1000),
}

# name, code, NPO, description (the Odoo suite's diets, in its order)
DIET_TYPES = [
	("عادي", "REG", 0, ""),
	("سكري", "DM", 0, "كربوهيدرات محسوبة، بدون سكر مضاف."),
	("قليل الملح (قلبي)", "LS", 0, "أقل من 2 غم صوديوم يومياً."),
	("الكلى", "REN", 0, "قليل البوتاسيوم والفسفور والبروتين، مع تقييد السوائل حسب الأمر الطبي."),
	("طري", "SOFT", 0, "سهل المضغ، بعد العمليات أو لكبار السن."),
	("سوائل صافية", "LIQ", 0, "ماء، شوربة صافية، عصير بدون لب، شاي."),
	("سوائل كاملة", "FLIQ", 0, "حليب، لبن، شوربات مخفوقة."),
	("عالي البروتين / عالي السعرات", "HP", 0, "الحروق، سوء التغذية، التئام الجروح."),
	("قليل الدهون", "LF", 0, "المرارة، التهاب البنكرياس، اضطرابات الدهون."),
	("أطفال", "PED", 0, "حصص أطفال."),
	("صائم (لا شيء عن طريق الفم)", "NPO", 1, "صيام: قبل العملية أو بأمر طبي."),
]
REGULAR_DIET = DIET_TYPES[0][0]
NPO_DIET = DIET_TYPES[-1][0]

DIET_FIELDS = {
	"Inpatient Record": [
		{
			"fieldname": "shifa_diet_section",
			"fieldtype": "Section Break",
			"label": "Diet",
			"insert_after": "diagnosis",
			"collapsible": 1,
		},
		{
			"fieldname": "shifa_diet_type",
			"fieldtype": "Link",
			"label": "Current Diet",
			"options": "Diet Type",
			"read_only": 1,
			"insert_after": "shifa_diet_section",
			"description": "From the latest Diet Order; the kitchen's meal sheets use it",
		},
		{
			"fieldname": "shifa_diet_instructions",
			"fieldtype": "Data",
			"label": "Diet Instructions",
			"read_only": 1,
			"insert_after": "shifa_diet_type",
		},
		{
			"fieldname": "shifa_diet_column",
			"fieldtype": "Column Break",
			"insert_after": "shifa_diet_instructions",
		},
		{
			"fieldname": "shifa_companion_meals",
			"fieldtype": "Int",
			"label": "Companion Meals per Meal",
			"read_only": 1,
			"insert_after": "shifa_diet_column",
		},
	],
}


def setup_support_services():
	if not frappe.db.exists("DocType", "Diet Type"):
		return
	if frappe.db.exists("DocType", "Inpatient Record"):
		create_custom_fields(DIET_FIELDS, ignore_validate=True, update=True)
	setup_diet_types()
	setup_support_items()
	_default_print_format("Instrument Set", INSTRUMENT_SET_LABEL)
	_default_print_format("Meal Sheet", MEAL_SHEET_PRINT_FORMAT)


def setup_diet_types():
	for sequence, (name, code, npo, description) in enumerate(DIET_TYPES):
		if frappe.db.exists("Diet Type", name) or frappe.db.exists("Diet Type", {"code": code}):
			continue
		frappe.get_doc(
			{"doctype": "Diet Type", "diet_name": name, "code": code, "is_npo": npo, "description": description, "sequence": sequence}
		).insert(ignore_permissions=True)


def setup_support_items():
	"""The billing items with their prices; needs the item groups and UOMs of the setup wizard."""
	uom = _service_uom()
	if not uom:
		return
	for field, (item_code, price) in SUPPORT_ITEMS.items():
		item = ensure_service_item(item_code, price, uom)
		if not frappe.db.get_single_value("Shifa Settings", field):
			frappe.db.set_single_value("Shifa Settings", field, item)
