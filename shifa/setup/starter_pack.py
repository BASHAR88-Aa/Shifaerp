"""Starter pack: common lab tests, medicines, imaging exams and operations, loaded with one command.

    bench --site <site> execute shifa.setup.starter_pack.load

A new hospital starts with empty lab test and medicine lists, so the doctor has nothing to order.
This fills them with what Iraqi hospitals use most (see shifa.setup.starter_data). It can be run
again at any time: anything already on the site, by name or item code, is left as the hospital
made it, so edited prices and ranges are never overwritten.
"""

import frappe
from frappe.utils import cstr, flt

from shifa.setup import starter_data as data
from shifa.setup.arabic import STRENGTH_UNITS
from shifa.setup.radiology import make_exam, setup_radiology

LAB_ITEM_GROUP = "Laboratory"
DRUG_ITEM_GROUP = "Drug"
LAB_CODE_PREFIX = "LAB-"


def load():
	"""Add the starter lab tests, imaging exams, medicines and operations that are not on the site yet."""
	frappe.flags.mute_messages = True  # Healthcare's per-record notes ("Item created") are noise here
	try:
		summary = {
			"lab_tests": load_lab_tests(),
			"imaging": load_imaging(),
			"medications": load_medications(),
			"operations": load_operations(),
		}
	finally:
		frappe.flags.mute_messages = False
	frappe.db.commit()
	_print_summary(summary)
	return summary


@frappe.whitelist()
def start() -> None:
	"""Shifa Settings > Load Starter Lists: runs in the background and tells the user the counts."""
	frappe.only_for("System Manager")
	frappe.enqueue("shifa.setup.starter_pack.load_and_notify", queue="long", timeout=1800, user=frappe.session.user)


def load_and_notify(user):
	try:
		summary = load()
		message = {
			key: {"added": result["added"], "existing": result["existing"], "failed": len(result["failed"])}
			for key, result in summary.items()
		}
		frappe.publish_realtime("shifa_starter_pack_loaded", {"summary": message}, user=user)
	except Exception:
		frappe.db.rollback()
		frappe.publish_realtime("shifa_starter_pack_loaded", {"error": frappe.get_traceback()}, user=user)
		raise


# ---------- Lab tests ----------


def lab_test_name(english, arabic):
	return f"{english} - {arabic}"


def load_lab_tests():
	_ensure_item_group(LAB_ITEM_GROUP)
	for department in (data.HAEM, data.BIOCHEM, data.SERO, data.MICRO, data.PATH):
		_ensure("Medical Department", department, {"department": department})
	samples = {row[4] for row in data.SINGLE_TESTS + data.PANELS + data.REPORTS}
	for sample in samples:
		_ensure("Lab Test Sample", sample, {"sample": sample})

	result = _counter()
	for code, english, arabic, section, sample, unit, normal_range, price in data.SINGLE_TESTS:
		doc = _lab_test(code, english, arabic, section, sample, price, "Single")
		doc["lab_test_uom"] = _lab_uom(unit)
		doc["lab_test_normal_range"] = normal_range
		_insert(doc, result, _lab_test_exists(code, doc["lab_test_name"]))

	for code, english, arabic, section, sample, price, lines in data.PANELS:
		doc = _lab_test(code, english, arabic, section, sample, price, "Compound")
		doc["normal_test_templates"] = [
			{"lab_test_event": line, "lab_test_uom": _lab_uom(unit), "normal_range": normal_range, "allow_blank": 1}
			for line, unit, normal_range in lines
		]
		_insert(doc, result, _lab_test_exists(code, doc["lab_test_name"]))

	for code, english, arabic, section, sample, price, sensitivity, headings in data.REPORTS:
		doc = _lab_test(code, english, arabic, section, sample, price, "Descriptive")
		doc["sensitivity"] = 1 if sensitivity else 0
		doc["descriptive_test_templates"] = [{"particulars": heading, "allow_blank": 1} for heading in headings]
		_insert(doc, result, _lab_test_exists(code, doc["lab_test_name"]))
	return result


def _lab_test(code, english, arabic, section, sample, price, template_type):
	return {
		"doctype": "Lab Test Template",
		"lab_test_name": lab_test_name(english, arabic),
		"lab_test_code": LAB_CODE_PREFIX + code,
		"lab_test_group": LAB_ITEM_GROUP,
		"department": section,
		"lab_test_template_type": template_type,
		"is_billable": 1,
		"lab_test_rate": price,
		"sample": sample,
		"sample_qty": 1,
	}


def _lab_test_exists(code, name):
	return bool(
		frappe.db.exists("Lab Test Template", name)
		or frappe.db.exists("Lab Test Template", {"lab_test_code": LAB_CODE_PREFIX + code})
		or frappe.db.exists("Item", LAB_CODE_PREFIX + code)
	)


def _lab_uom(unit):
	if not unit:
		return None
	_ensure("Lab Test UOM", unit, {"lab_test_uom": unit})
	return unit


# ---------- Imaging ----------


def load_imaging():
	setup_radiology()  # the department, print format and the first 14 exams
	result = _counter()
	if not frappe.db.exists("Item Group", "Services"):
		result["failed"].append(("Imaging", "Item Group 'Services' is missing; finish the setup wizard first"))
		return result
	for exam, abbr in data.IMAGING:
		if frappe.db.exists("Observation Template", exam) or frappe.db.exists("Item", exam):
			result["existing"] += 1
			continue
		_savepoint_run(lambda exam=exam, abbr=abbr: make_exam(exam, abbr), exam, result)
	return result


# ---------- Operations ----------


def load_operations():
	"""The common operations, each billable at its fee with its anaesthesia fee (shifa.surgery)."""
	from shifa.setup.clinical_lists import setup_departments
	from shifa.setup.surgery import setup_surgery

	result = _counter()
	if not frappe.db.exists("Item Group", "Services") or not frappe.db.exists("DocType", "Clinical Procedure Template"):
		result["failed"].append(("Operations", "Item Group 'Services' is missing; finish the setup wizard first"))
		return result
	setup_departments()
	setup_surgery()  # the anaesthesia fee field
	for code, english, arabic, department, fee, anaesthesia_fee, minutes in data.OPERATIONS:
		exists = frappe.db.exists("Clinical Procedure Template", arabic) or frappe.db.exists("Item", code)
		_insert(
			{
				"doctype": "Clinical Procedure Template",
				"template": arabic,
				"description": english,
				"item_code": code,
				"item_group": "Services",
				"medical_department": department if frappe.db.exists("Medical Department", department) else None,
				"is_billable": 1,
				"rate": fee,
				"shifa_anaesthesia_fee": anaesthesia_fee,
				"default_duration": minutes * 60,
			},
			result,
			exists,
			set_name=arabic,
		)
	return result


# ---------- Medicines ----------


def medication_item_code(generic, strength, unit, form):
	return f"{generic} {_number(strength)}{unit} {form}"


def load_medications():
	result = _counter()
	price_list = frappe.db.get_single_value("Selling Settings", "selling_price_list")
	if not price_list:
		result["failed"].append(("Medication", "No default selling price list; finish the setup wizard first"))
		return result
	_ensure_item_group(DRUG_ITEM_GROUP)
	for unit in set(STRENGTH_UNITS) | {row[2] for row in data.MEDICATIONS}:
		_ensure("UOM", unit, {"uom_name": unit})

	for generic, strength, unit, form, medication_class, brand, dosage, duration in data.MEDICATIONS:
		item_code = medication_item_code(generic, strength, unit, form)
		existing = frappe.db.exists(
			"Medication", {"generic_name": generic, "strength": strength, "strength_uom": unit, "dosage_form": form}
		) or frappe.db.exists("Medication Linked Item", {"item_code": item_code, "parenttype": "Medication"})
		if existing:
			result["existing"] += 1
			continue

		_ensure("Dosage Form", form, {"dosage_form": form})
		_ensure_medication_class(medication_class)
		if brand:
			_ensure("Brand", brand, {"brand": brand})
		linked_item = {
			"item_code": item_code,
			"item_group": DRUG_ITEM_GROUP,
			"brand": brand,
			"is_billable": 1,
			"rate": 0,  # each hospital prices its own stock
			"description": f"{generic} {_number(strength)} {unit} {form}" + (f" ({brand})" if brand else ""),
		}
		if frappe.db.exists("Item", item_code):  # the pharmacy made this item by hand: link it as it is
			linked_item["stock_uom"] = frappe.db.get_value("Item", item_code, "stock_uom")
		doc = {
			"doctype": "Medication",
			"generic_name": generic,
			"strength": strength,
			"strength_uom": unit,
			"dosage_form": form,
			"medication_class": medication_class,
			"is_orderable": 1,
			"price_list": price_list,
			"default_prescription_dosage": dosage if dosage and frappe.db.exists("Prescription Dosage", dosage) else None,
			"default_prescription_duration": _duration(duration),
			"linked_items": [linked_item],
		}
		_insert(doc, result, False, set_name=f"{form} {generic} {_number(strength)}{unit}")
	return result


def _number(value):
	"""500.0 -> "500", 0.5 -> "0.5": a medicine's strength as it is written on the box."""
	return cstr(int(value)) if flt(value) == int(flt(value)) else cstr(value)


def _duration(name):
	if not name:
		return None
	if not frappe.db.exists("Prescription Duration", name):
		number, period = name.split(" ", 1)
		frappe.get_doc({"doctype": "Prescription Duration", "number": int(number), "period": period}).insert(
			ignore_permissions=True
		)
	return name


def _ensure_medication_class(name):
	if not frappe.db.exists("Medication Class", name):
		frappe.get_doc({"doctype": "Medication Class", "medication_class": name}).insert(ignore_permissions=True)


# ---------- Helpers ----------


def _counter():
	return {"added": 0, "existing": 0, "failed": []}


def _ensure(doctype, name, values):
	if not frappe.db.exists(doctype, name):
		frappe.get_doc({"doctype": doctype, **values}).insert(ignore_permissions=True)


def _ensure_item_group(name):
	if not frappe.db.exists("Item Group", name):
		root = frappe.db.get_value("Item Group", {"is_group": 1, "parent_item_group": ("in", ("", None))}, "name")
		frappe.get_doc(
			{"doctype": "Item Group", "item_group_name": name, "parent_item_group": root, "is_group": 0}
		).insert(ignore_permissions=True)


def _insert(doc, result, exists, set_name=None):
	if exists:
		result["existing"] += 1
		return
	label = doc.get("lab_test_name") or set_name

	def insert():
		record = frappe.get_doc(doc)
		record.insert(ignore_permissions=True, set_name=set_name)

	_savepoint_run(insert, label, result)


def _savepoint_run(fn, label, result):
	"""One bad record (say, an item code the hospital already uses) is reported, not fatal."""
	frappe.db.savepoint("shifa_starter_pack")
	try:
		fn()
		result["added"] += 1
	except Exception as error:  # noqa: BLE001
		frappe.db.rollback(save_point="shifa_starter_pack")
		frappe.clear_last_message()
		result["failed"].append((label, cstr(error)[:200]))


def _print_summary(summary):
	titles = {"lab_tests": "Lab tests", "imaging": "Imaging exams", "medications": "Medicines", "operations": "Operations"}
	for key, result in summary.items():
		print(f"{titles[key]}: {result['added']} added, {result['existing']} already there, {len(result['failed'])} failed")
		for label, error in result["failed"]:
			print(f"   - {label}: {error}")
