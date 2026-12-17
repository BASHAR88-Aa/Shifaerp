"""Drug safety: the fields the check writes on prescriptions, the controlled-drug flag on items, and a
starting list of drug interactions and allergy ingredients (shifa.pharmacy.safety)."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from shifa.pharmacy.safety import normalise


def _override_fields(insert_after):
	return [
		{
			"fieldname": "shifa_drug_alerts",
			"fieldtype": "Small Text",
			"label": "Drug Safety Alerts",
			"insert_after": insert_after,
			"read_only": 1,
			"no_copy": 1,
			"depends_on": "eval:doc.shifa_drug_alerts",
		},
		{
			"fieldname": "shifa_override_drug_alerts",
			"fieldtype": "Check",
			"label": "Override Drug Safety Alerts",
			"insert_after": "shifa_drug_alerts",
			"no_copy": 1,
			"description": "Prescribe despite an allergy or a major interaction. Write the reason below.",
		},
		{
			"fieldname": "shifa_override_reason",
			"fieldtype": "Small Text",
			"label": "Override Reason",
			"insert_after": "shifa_override_drug_alerts",
			"no_copy": 1,
			"depends_on": "eval:doc.shifa_override_drug_alerts",
			"mandatory_depends_on": "eval:doc.shifa_override_drug_alerts",
		},
		{
			"fieldname": "shifa_override_by",
			"fieldtype": "Link",
			"options": "User",
			"label": "Overridden By",
			"insert_after": "shifa_override_reason",
			"read_only": 1,
			"no_copy": 1,
			"depends_on": "eval:doc.shifa_override_by",
		},
	]


CUSTOM_FIELDS = {
	"Patient Encounter": _override_fields("drug_prescription"),
	"Inpatient Medication Order": _override_fields("medication_orders"),
	"Item": [
		{
			"fieldname": "shifa_controlled_drug",
			"fieldtype": "Check",
			"label": "Controlled Drug",
			"insert_after": "is_stock_item",
			"description": "Narcotic / psychotropic drug recorded in the controlled drugs register.",
			"in_standard_filter": 1,
		}
	],
	"Allergy": [
		{
			"fieldname": "shifa_allergy_ingredients",
			"fieldtype": "Small Text",
			"label": "Related Ingredients",
			"insert_after": "substance",
			"description": 'Comma separated active ingredients that trigger this allergy, and the names staff type for it, e.g. "amoxicillin, ampicillin, بنسلين".',
		}
	],
}

# (ingredient A, ingredient B, severity, effect, advice), from the hospital's previous system.
INTERACTIONS = [
	("Warfarin", "Aspirin", "Major", "زيادة كبيرة في خطر النزف.", "تجنب الجمع إلا بقرار الاختصاص، وراقب INR وعلامات النزف."),
	("Warfarin", "Ibuprofen", "Major", "زيادة خطر النزف المعدي المعوي.", "استخدم الباراسيتامول بدل الإيبوبروفين للألم."),
	(
		"Ibuprofen",
		"Aspirin",
		"Moderate",
		"قد يقلل الإيبوبروفين من التأثير الواقي للقلب للأسبرين بجرعة منخفضة.",
		"أعطِ الأسبرين قبل الإيبوبروفين بساعتين على الأقل، أو اختر مسكناً آخر.",
	),
	(
		"Ceftriaxone",
		"Calcium",
		"Contraindicated",
		"لا تخلط ولا تعطِ وريدياً معاً: خطر ترسب سيفترياكسون مع الكالسيوم.",
		"لا تعطهما بنفس الخط الوريدي، وخصوصاً لحديثي الولادة.",
	),
	(
		"Clarithromycin",
		"Simvastatin",
		"Contraindicated",
		"خطر انحلال العضلات المخططة.",
		"أوقف السمفاستاتين خلال كورس الكلاريثرومايسين أو اختر مضاداً حيوياً آخر.",
	),
	("Sildenafil", "Nitroglycerin", "Contraindicated", "هبوط شديد في ضغط الدم.", "لا تعطِ النترات خلال 24 ساعة من السيلدينافيل."),
	(
		"Metformin",
		"Iodinated contrast",
		"Major",
		"خطر الحماض اللبني؛ أوقف الميتفورمين حول فحوصات الصبغة.",
		"أوقف الميتفورمين يوم الفحص و48 ساعة بعده، وافحص وظائف الكلى قبل إعادته.",
	),
	(
		"Omeprazole",
		"Clopidogrel",
		"Moderate",
		"الأوميبرازول يقلل التأثير المضاد للصفائح للكلوبيدوجريل.",
		"استخدم البانتوبرازول بدل الأوميبرازول.",
	),
	(
		"Amoxicillin",
		"Methotrexate",
		"Major",
		"انخفاض تصفية الميثوتريكسات وزيادة سميته.",
		"تجنب الجمع، أو راقب تعداد الدم ووظائف الكلى.",
	),
	(
		"Salbutamol",
		"Propranolol",
		"Major",
		"حاصرات بيتا غير الانتقائية تعاكس توسيع القصبات وقد تسبب تشنجاً قصبياً.",
		"تجنب البروبرانولول لمرضى الربو، واستخدم حاصر بيتا انتقائياً بحذر.",
	),
]

# Allergy -> (its medication class, related ingredients: English generic names and the Arabic
# names staff type). Marley's allergy list has the first two; the third is the aspirin / NSAID
# cross-allergy the hospital records.
ALLERGY_INGREDIENTS = {
	"Penicillin": (
		"Penicillins",
		"penicillin, amoxicillin, ampicillin, cloxacillin, flucloxacillin, piperacillin, بنسلين, البنسلين",
	),
	"Sulfonamide Antibacterial": ("Sulfonamides and Trimethoprim", "sulfamethoxazole, sulfasalazine, sulfadiazine, سلفا"),
	"Aspirin and NSAIDs": (
		"Non-Steroidal Anti-Inflammatory Drugs",
		"aspirin, acetylsalicylic, ibuprofen, diclofenac, naproxen, ketorolac, mefenamic, أسبرين, اسبرين",
	),
}


def setup_drug_safety():
	create_custom_fields(
		{dt: fields for dt, fields in CUSTOM_FIELDS.items() if frappe.db.exists("DocType", dt)},
		ignore_validate=True,
	)
	frappe.clear_cache(doctype="Allergy")
	seed_interactions()
	seed_allergy_ingredients()


def seed_interactions():
	if not frappe.db.exists("DocType", "Drug Interaction"):
		return
	existing = {
		frozenset((normalise(a), normalise(b)))
		for a, b in frappe.get_all("Drug Interaction", fields=["ingredient_a", "ingredient_b"], as_list=True)
	}
	for a, b, severity, effect, advice in INTERACTIONS:
		if frozenset((normalise(a), normalise(b))) in existing:
			continue
		frappe.get_doc(
			{
				"doctype": "Drug Interaction",
				"ingredient_a": a,
				"ingredient_b": b,
				"severity": severity,
				"effect": effect,
				"advice": advice,
			}
		).insert(ignore_permissions=True)


def seed_allergy_ingredients():
	"""Fill the related ingredients of these allergies, keeping anything the hospital wrote."""
	if not frappe.db.exists("DocType", "Allergy"):
		return
	for allergy, (medication_class, ingredients) in ALLERGY_INGREDIENTS.items():
		if frappe.db.exists("Allergy", allergy):
			if not frappe.db.get_value("Allergy", allergy, "shifa_allergy_ingredients"):
				frappe.db.set_value("Allergy", allergy, "shifa_allergy_ingredients", ingredients)
			continue
		if not frappe.db.exists("Medication Class", medication_class):
			frappe.get_doc({"doctype": "Medication Class", "medication_class": medication_class}).insert(
				ignore_permissions=True
			)
		frappe.get_doc(
			{
				"doctype": "Allergy",
				"allergy_name": allergy,
				"category": "Medication",
				"substance_type": "Medication Class",
				"substance": medication_class,
				"shifa_allergy_ingredients": ingredients,
			}
		).insert(ignore_permissions=True)
