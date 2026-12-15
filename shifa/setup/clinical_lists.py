"""Common complaints and diagnoses, in Arabic with the ICD-10 code, so the doctor picks from a
list on the first day instead of typing every diagnosis. The hospital adds its own as it goes."""

import frappe

DIAGNOSES = [
	("التهاب البلعوم الحاد", "J02.9"),
	("التهاب اللوزتين الحاد", "J03.9"),
	("نزلة برد (التهاب الأنف والبلعوم)", "J00"),
	("التهاب الجيوب الأنفية الحاد", "J01.9"),
	("التهاب القصبات الحاد", "J20.9"),
	("ذات الرئة", "J18.9"),
	("الربو", "J45.9"),
	("التهاب الأذن الوسطى", "H66.9"),
	("التهاب المعدة والأمعاء", "A09"),
	("التهاب المعدة", "K29.7"),
	("ارتجاع المريء", "K21.9"),
	("قرحة المعدة", "K25.9"),
	("الإمساك", "K59.0"),
	("القولون العصبي", "K58.9"),
	("التهاب الزائدة الدودية الحاد", "K35.8"),
	("حصى المرارة", "K80.2"),
	("البواسير", "K64.9"),
	("فتق إربي", "K40.9"),
	("التهاب المجاري البولية", "N39.0"),
	("حصى الكلية", "N20.0"),
	("ارتفاع ضغط الدم", "I10"),
	("داء السكري النوع الثاني", "E11.9"),
	("داء السكري النوع الأول", "E10.9"),
	("فقر الدم بنقص الحديد", "D50.9"),
	("قصور الغدة الدرقية", "E03.9"),
	("ارتفاع دهون الدم", "E78.5"),
	("الذبحة الصدرية", "I20.9"),
	("قصور القلب", "I50.9"),
	("الصداع النصفي", "G43.9"),
	("صداع التوتر", "G44.2"),
	("ألم أسفل الظهر", "M54.5"),
	("خشونة الركبة", "M17.9"),
	("التهاب المفاصل الرثوي", "M06.9"),
	("التهاب الجلد التحسسي", "L30.9"),
	("حب الشباب", "L70.0"),
	("الحساسية الأنفية", "J30.4"),
	("التهاب الملتحمة", "H10.9"),
	("الحمى غير المحددة", "R50.9"),
	("الجفاف", "E86"),
	("الحمل الطبيعي - متابعة", "Z34.9"),
	("القلق", "F41.9"),
	("الاكتئاب", "F32.9"),
	("كوفيد-19", "U07.1"),
	("جرح سطحي", "T14.0"),
	("كسر - غير محدد", "T14.2"),
]

COMPLAINTS = [
	"حرارة", "سعال", "ألم بالبلعوم", "رشح", "صداع", "دوخة", "ضيق نفس", "ألم بالصدر", "خفقان",
	"ألم بالبطن", "غثيان", "تقيؤ", "إسهال", "إمساك", "حرقة بالمعدة", "حرقة بالإدرار", "ألم بالظهر",
	"ألم بالمفاصل", "حكة", "طفح جلدي", "تعب عام", "فقدان الشهية", "نزف", "ألم بالأذن", "احمرار العين",
]


# Injection schedules Healthcare lacks: a single dose given now (STAT) and round-the-clock doses.
# A STAT dose is due at midnight of the day it is ordered, so it shows on the nurse's list as due
# straight away.
DOSAGES = {
	"STAT": ["00:00:00"],
	"q6h": ["06:00:00", "12:00:00", "18:00:00", "23:59:00"],
	"q8h": ["06:00:00", "14:00:00", "22:00:00"],
	"q12h": ["08:00:00", "20:00:00"],
}
ONE_DOSE = "1 Day"


def setup_dosages():
	if not frappe.db.exists("DocType", "Prescription Dosage"):
		return
	for name, times in DOSAGES.items():
		if not frappe.db.exists("Prescription Dosage", name):
			frappe.get_doc(
				{
					"doctype": "Prescription Dosage",
					"dosage": name,
					"dosage_strength": [{"strength": 1, "strength_time": time} for time in times],
				}
			).insert(ignore_permissions=True)
	if not frappe.db.exists("Prescription Duration", ONE_DOSE):
		frappe.get_doc({"doctype": "Prescription Duration", "number": 1, "period": "Day"}).insert(ignore_permissions=True)


def setup_clinical_lists():
	setup_dosages()
	if frappe.db.exists("DocType", "Diagnosis"):
		for name, code in DIAGNOSES:
			label = f"{name} ({code})"
			if not frappe.db.exists("Diagnosis", label):
				frappe.get_doc({"doctype": "Diagnosis", "diagnosis": label}).insert(ignore_permissions=True)
	if frappe.db.exists("DocType", "Complaint"):
		for complaint in COMPLAINTS:
			if not frappe.db.exists("Complaint", complaint):
				frappe.get_doc({"doctype": "Complaint", "complaints": complaint}).insert(ignore_permissions=True)
