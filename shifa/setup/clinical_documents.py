"""Consent forms and medical certificates: the hospital's consent templates in Arabic, and the Arabic
print formats as the default for both documents."""

import frappe

CONSENT_PRINT_FORMAT = "Shifa Patient Consent"
CERTIFICATE_PRINT_FORMAT = "Shifa Medical Certificate"

# (name, type, requires witness, requires doctor signature, body). Placeholders are filled for each
# patient: {patient} {age} {national_id} {file_number} {doctor} {procedure} {date} {hospital}
CONSENT_TEMPLATES = [
	(
		"موافقة عامة على العلاج",
		"General Treatment",
		0,
		0,
		(
			"<p>أنا الموقّع أدناه <b>{patient}</b>، العمر {age}، رقم الهوية {national_id}، أوافق على تلقي الفحص الطبي"
			" والتحاليل والعلاج الذي يراه الكادر الطبي في <b>{hospital}</b> ضرورياً.</p>"
			"<p>أؤكد أن المعلومات التي قدمتها عن صحتي صحيحة وكاملة، وأوافق على استخدام بياناتي الطبية لعلاجي مع"
			" الحفاظ على سريتها.</p>"
			"<p>أوافق على دفع كلفة الخدمات حسب قائمة أسعار المستشفى وتغطية التأمين الخاصة بي.</p>"
			"<p>التاريخ: {date}</p>"
		),
	),
	(
		"موافقة على الرقود",
		"Admission",
		1,
		0,
		(
			"<p>أنا <b>{patient}</b>، أوافق على الرقود في <b>{hospital}</b> تحت إشراف الدكتور {doctor}.</p>"
			"<p>أوافق على الالتزام بتعليمات المستشفى بخصوص أوقات الزيارة والمرافقين والسلامة والدفع، وأنا مسؤول عن"
			" أغراضي الشخصية.</p>"
			"<p>التاريخ: {date}</p>"
		),
	),
	(
		"موافقة مستنيرة على العملية الجراحية",
		"Surgery / Procedure",
		1,
		1,
		(
			"<p>أنا <b>{patient}</b>، العمر {age}، أوافق على أن يجري الدكتور <b>{doctor}</b> والفريق الجراحي العملية"
			" التالية: <b>{procedure}</b>.</p>"
			"<p>شرح لي الطبيب بلغة أفهمها: طبيعة العملية والغرض منها، والفوائد المتوقعة، والمخاطر والمضاعفات المحتملة"
			" (ومنها النزف، الالتهاب، إصابة الأعضاء المجاورة، مضاعفات التخدير، ونادراً الوفاة)، والعلاجات البديلة،"
			" وعواقب عدم إجراء العملية.</p>"
			"<p>أوافق على أن يجري الجراح إجراءات إضافية إذا ظهر أثناء العملية ما يجعلها ضرورية لحماية حياتي أو صحتي.</p>"
			"<p>أُتيحت لي فرصة طرح الأسئلة وتمت الإجابة على كل أسئلتي.</p>"
			"<p>التاريخ: {date}</p>"
		),
	),
	(
		"موافقة على التخدير",
		"Anaesthesia",
		1,
		1,
		(
			"<p>أنا <b>{patient}</b>، أوافق على تلقي التخدير (عام، شوكي، ناحي، موضعي أو تهدئة) الذي يختاره طبيب"
			" التخدير لـ: <b>{procedure}</b>.</p>"
			"<p>تم شرح المخاطر لي، ومنها الغثيان، التهاب الحلق، الصداع، إصابة الأسنان، تفاعلات الحساسية، مشاكل التنفس"
			" أو القلب، ونادراً مضاعفات خطيرة. أؤكد أنني التزمت بتعليمات الصيام وصرّحت بكل أدويتي وحساسياتي.</p>"
			"<p>التاريخ: {date}</p>"
		),
	),
	(
		"موافقة على نقل الدم",
		"Blood Transfusion",
		1,
		1,
		(
			"<p>أنا <b>{patient}</b>، أوافق على تلقي الدم أو مشتقاته إذا رأى الدكتور {doctor} ضرورة لذلك.</p>"
			"<p>تم إعلامي أن نقل الدم قد يسبب تفاعلات مثل الحمى والحساسية، ونادراً العدوى، رغم فحص الدم حسب المعايير"
			" الوطنية.</p>"
			"<p>التاريخ: {date}</p>"
		),
	),
	(
		"موافقة على المادة الظليلة (الصبغة)",
		"Contrast Media",
		0,
		1,
		(
			"<p>أنا <b>{patient}</b>، أوافق على حقن المادة الظليلة لإجراء الفحص: <b>{procedure}</b>.</p>"
			"<p>صرّحت بأي حساسية أو ربو أو مرض كلوي أو علاج للسكري (ميتفورمين) أو حمل. وتم إعلامي بالتفاعلات المحتملة"
			" (حرارة، غثيان، طفح، ونادراً حساسية شديدة أو أذى للكلى).</p>"
			"<p>التاريخ: {date}</p>"
		),
	),
	(
		"خروج على مسؤولية المريض",
		"Discharge Against Medical Advice",
		1,
		1,
		(
			"<p>أنا <b>{patient}</b>، أصرّ على مغادرة <b>{hospital}</b> خلافاً لنصيحة الدكتور {doctor}.</p>"
			"<p>شرح لي الطبيب مخاطر المغادرة قبل انتهاء العلاج، والتي قد تشمل تدهور حالتي أو ضرراً دائماً أو الوفاة."
			" أتحمل المسؤولية الكاملة عن هذا القرار وأُخلي المستشفى وكادره من أي عواقب.</p>"
			"<p>التاريخ: {date}</p>"
		),
	),
	(
		"موافقة على التصوير الطبي",
		"Photography / Recording",
		1,
		0,
		(
			"<p>أنا <b>{patient}</b>، أوافق على التقاط صور أو فيديو لملفي الطبي. لن تُنشر أو تُستخدم للتعليم دون إخفاء"
			" هويتي، ولن تُستخدم للإعلان أبداً دون موافقتي الخطية المنفصلة.</p>"
			"<p>التاريخ: {date}</p>"
		),
	),
]


def setup_clinical_documents():
	setup_consent_templates()
	_default_print_format("Patient Consent", CONSENT_PRINT_FORMAT)
	_default_print_format("Medical Certificate", CERTIFICATE_PRINT_FORMAT)


def setup_consent_templates():
	"""Add the templates the hospital does not have yet; a template it edited is kept as it is."""
	if not frappe.db.exists("DocType", "Consent Template"):
		return
	for name, consent_type, witness, doctor, body in CONSENT_TEMPLATES:
		if frappe.db.exists("Consent Template", name):
			continue
		frappe.get_doc(
			{
				"doctype": "Consent Template",
				"template_name": name,
				"consent_type": consent_type,
				"requires_witness": witness,
				"requires_doctor_signature": doctor,
				"body": body,
			}
		).insert(ignore_permissions=True)


def _default_print_format(doctype, print_format):
	if not frappe.db.exists("Print Format", print_format) or frappe.get_meta(doctype).default_print_format:
		return
	from frappe.custom.doctype.property_setter.property_setter import make_property_setter

	make_property_setter(
		doctype, None, "default_print_format", print_format, "Data", for_doctype=True, validate_fields_for_doctype=False
	)
