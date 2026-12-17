"""Drug safety when the doctor prescribes: the patient's allergies and drug-drug interactions.

Each medicine is matched on its active ingredients: the Medication's generic name ("Amoxicillin +
Clavulanic Acid" is two), the medications a combination is made of, and the Medication Class it
sits under. The patient's allergies come from the Patient Allergy records and the free-text
"Allergies" note on the patient. An Allergy names its ingredients through its substance (a
Medication Class covers every class under it, e.g. Penicillins covers Amoxicillin) and through
Shifa's "Related Ingredients" field, which also holds the Arabic names staff type ("بنسلين").

An allergy, or a Major or Contraindicated interaction, stops the save unless the doctor ticks
"Override Drug Safety Alerts" and writes a reason; Moderate and Minor interactions and two
medicines with the same ingredient only warn. Every alert is written on the document, with who
overrode it. Marley's own medication alerts (Healthcare Settings) keep working beside these."""

import re

import frappe
from frappe import _

BLOCKING_SEVERITIES = ("Major", "Contraindicated")
SEVERITIES = ("Minor", "Moderate", "Major", "Contraindicated")

ALERTS_FIELD = "shifa_drug_alerts"
OVERRIDE_FIELD = "shifa_override_drug_alerts"
REASON_FIELD = "shifa_override_reason"
OVERRIDE_BY_FIELD = "shifa_override_by"

# A keyword shorter than this only matches a whole ingredient, never part of one.
MIN_PART_MATCH = 4

SPLIT = re.compile(r"\s*(?:\+|,|،|;|؛|\n|/| and | و )\s*")


def normalise(text):
	return re.sub(r"\s+", " ", (text or "").strip().lower())


def words(text):
	return [w for w in (normalise(part) for part in SPLIT.split(text or "")) if w]


def matches(keyword, terms):
	"""The keyword is one of the terms, or (when long enough) part of one: "penicillin" matches
	"benzylpenicillin", "calcium" matches "calcium gluconate"."""
	for term in terms:
		if keyword == term or (len(keyword) >= MIN_PART_MATCH and keyword in term):
			return term
	return None


# ---------- What a medicine is made of ----------


def medicine(medication=None, item=None):
	"""(label, ingredients, classes) of a prescription row's medicine."""
	if not medication and item:
		medication = medication_of_item(item)
	ingredients, classes = set(), set()
	label = medication or item
	if medication:
		info = frappe.db.get_value(
			"Medication", medication, ["name", "generic_name", "medication_class", "is_combination"], as_dict=True
		)
		if info:
			ingredients.update(words(info.generic_name or info.name))
			if info.medication_class:
				classes.update(class_and_ancestors(info.medication_class))
			if info.is_combination:
				for part in frappe.get_all(
					"Medication Ingredient", filters={"parent": medication, "parenttype": "Medication"}, pluck="medication"
				):
					generic = frappe.db.get_value("Medication", part, "generic_name") or part
					ingredients.update(words(generic))
	if not ingredients and item:
		ingredients.update(words(frappe.db.get_value("Item", item, "item_name") or item))
	return label, ingredients, classes


def medication_of_item(item):
	linked = frappe.qb.DocType("Medication Linked Item")
	rows = (
		frappe.qb.from_(linked)
		.select(linked.parent)
		.where(linked.parenttype == "Medication")
		.where((linked.item == item) | (linked.item_code == item))
		.limit(1)
		.run()
	)
	return rows[0][0] if rows else None


def class_and_ancestors(medication_class):
	bounds = frappe.db.get_value("Medication Class", medication_class, ["lft", "rgt"])
	if not bounds or not bounds[0]:
		return {normalise(medication_class)}
	names = frappe.get_all(
		"Medication Class", filters={"lft": ("<=", bounds[0]), "rgt": (">=", bounds[1])}, pluck="name"
	)
	return {normalise(n) for n in names} | {normalise(medication_class)}


# ---------- What the patient is allergic to ----------


def allergy_keywords(allergy):
	"""The ingredients an Allergy record covers."""
	info = frappe.db.get_value(
		"Allergy", allergy, ["allergy_name", "substance_type", "substance", "shifa_allergy_ingredients"], as_dict=True
	)
	if not info:
		return {normalise(allergy)}
	keywords = {normalise(info.allergy_name)} | set(words(info.shifa_allergy_ingredients))
	if info.substance_type == "Medication Class" and info.substance:
		bounds = frappe.db.get_value("Medication Class", info.substance, ["lft", "rgt"])
		if bounds and bounds[0]:
			keywords.update(
				normalise(n)
				for n in frappe.get_all(
					"Medication Class", filters={"lft": (">=", bounds[0]), "rgt": ("<=", bounds[1])}, pluck="name"
				)
			)
		keywords.add(normalise(info.substance))
	elif info.substance_type == "Medication" and info.substance:
		keywords.update(medicine(info.substance)[1])
	return {k for k in keywords if k}


def patient_allergies(patient):
	"""[(allergy as recorded, keywords)] for the patient's active allergies and free-text note."""
	if not patient:
		return []
	allergies = []
	for name in frappe.get_all("Patient Allergy", filters={"patient": patient, "status": "Active"}, pluck="allergy"):
		if name:
			allergies.append((name, allergy_keywords(name)))
	for word in words(frappe.db.get_value("Patient", patient, "allergies")):
		allergies.append((word, free_text_keywords(word)))
	return allergies


def free_text_keywords(word):
	"""A word typed in the patient's allergy note: an Allergy of that name, or one that lists it as a
	related ingredient (so "بنسلين" covers every penicillin), else the word itself."""
	allergy = frappe.db.get_value("Allergy", {"allergy_name": word}, "name")
	if not allergy:
		for name, related in frappe.get_all(
			"Allergy",
			filters={"shifa_allergy_ingredients": ("like", f"%{word}%")},
			fields=["name", "shifa_allergy_ingredients"],
			as_list=True,
		):
			if word in words(related):
				allergy = name
				break
	return (allergy_keywords(allergy) | {word}) if allergy else {word}


# ---------- The check ----------


def get_interactions():
	return frappe.get_all(
		"Drug Interaction",
		filters={"disabled": 0},
		fields=["name", "ingredient_a", "ingredient_b", "severity", "effect", "advice"],
	)


def check(patient, medicines):
	"""Alerts for these medicines: a list of dicts with level ("block" or "warn") and message.

	`medicines` is a list of (label, ingredients, classes), one per distinct medicine."""
	alerts = []
	for label, ingredients, classes in medicines:
		terms = ingredients | classes
		for allergy, keywords in patient_allergies(patient):
			hit = next((t for t in (matches(k, terms) for k in keywords) if t), None)
			if hit:
				alerts.append(
					{
						"level": "block",
						"kind": "Allergy",
						"message": _("Allergy: the patient is allergic to {0} and {1} contains {2}").format(
							allergy, label, hit
						),
					}
				)
				break

	rules = get_interactions()
	for i, (label_a, ingredients_a, classes_a) in enumerate(medicines):
		for label_b, ingredients_b, classes_b in medicines[i + 1 :]:
			terms_a, terms_b = ingredients_a | classes_a, ingredients_b | classes_b
			for rule in rules:
				a, b = normalise(rule.ingredient_a), normalise(rule.ingredient_b)
				if (matches(a, terms_a) and matches(b, terms_b)) or (matches(a, terms_b) and matches(b, terms_a)):
					message = _("Interaction ({0}): {1} with {2}").format(_(rule.severity), label_a, label_b)
					if rule.effect:
						message += ". " + rule.effect
					if rule.advice:
						message += " " + _("Advice: {0}").format(rule.advice)
					alerts.append(
						{
							"level": "block" if rule.severity in BLOCKING_SEVERITIES else "warn",
							"kind": "Interaction",
							"severity": rule.severity,
							"message": message,
						}
					)
			same = ingredients_a & ingredients_b
			if same:
				alerts.append(
					{
						"level": "warn",
						"kind": "Duplicate",
						"message": _("Duplicate: {0} and {1} have the same active ingredient ({2})").format(
							label_a, label_b, ", ".join(sorted(same))
						),
					}
				)
	alerts.sort(key=lambda a: 0 if a["level"] == "block" else 1)
	return alerts


def distinct_medicines(rows):
	"""(medication, item) pairs -> one medicine per distinct pair, in order."""
	seen, medicines = set(), []
	for medication, item in rows:
		key = medication or item
		if not key or key in seen:
			continue
		seen.add(key)
		medicines.append(medicine(medication, item))
	return medicines


def apply(doc, rows):
	"""Run the check on a document and record it; refuse the save on a blocking alert the doctor
	has not overridden with a reason."""
	submitting = doc.docstatus == 1 and doc.get("_action") == "submit"
	if (doc.docstatus != 0 and not submitting) or doc.flags.get("shifa_skip_drug_safety"):
		return
	alerts = check(doc.patient, distinct_medicines(rows)) if doc.patient else []
	doc.set(ALERTS_FIELD, "\n".join(a["message"] for a in alerts) or None)
	blocking = [a for a in alerts if a["level"] == "block"]
	if blocking:
		reason = (doc.get(REASON_FIELD) or "").strip()
		if not (doc.get(OVERRIDE_FIELD) and reason):
			frappe.throw(
				as_html(blocking)
				+ "<p>"
				+ _('Tick "Override Drug Safety Alerts" and write the reason to prescribe anyway.')
				+ "</p>",
				title=_("Drug Safety"),
			)
		if not doc.get(OVERRIDE_BY_FIELD):
			doc.set(OVERRIDE_BY_FIELD, frappe.session.user)
	else:
		# nothing was overridden
		doc.set(OVERRIDE_BY_FIELD, None)
	warnings = [a for a in alerts if a["level"] == "warn"]
	if warnings:
		frappe.msgprint(as_html(warnings), title=_("Drug Safety"), indicator="orange")


def as_html(alerts):
	return "<ul>" + "".join(f"<li>{frappe.utils.escape_html(a['message'])}</li>" for a in alerts) + "</ul>"


# ---------- Document hooks ----------


def check_encounter(doc, method=None):
	apply(doc, [(row.medication, row.drug_code) for row in doc.get("drug_prescription") or []])


def check_medication_order(doc, method=None):
	# A ward order made from an encounter carries the override the doctor gave on it.
	if not doc.get(OVERRIDE_FIELD) and doc.get("patient_encounter"):
		override = frappe.db.get_value(
			"Patient Encounter", doc.patient_encounter, [OVERRIDE_FIELD, REASON_FIELD, OVERRIDE_BY_FIELD], as_dict=True
		)
		if override and override.get(OVERRIDE_FIELD) and override.get(REASON_FIELD):
			doc.update(override)
	apply(doc, [(None, row.drug) for row in doc.get("medication_orders") or []])


@frappe.whitelist()
def get_alerts(patient: str, rows: str | list) -> list:
	"""The alerts the form shows while the doctor is still prescribing. rows: [[medication, item], ...]"""
	frappe.has_permission("Patient", "read", patient, throw=True)
	rows = frappe.parse_json(rows) if isinstance(rows, str) else rows
	return check(patient, distinct_medicines([tuple(r)[:2] for r in rows or []]))
