"""A meal sheet: one meal of one day for every admitted patient, by ward and bed, with the diet,
instructions, food allergies, NPO flag and companion meals. The kitchen loads the patients (and
reloads them until the meals are prepared, so diet changes are followed), cooks from the production
summary, and each ward confirms its delivery. Delivered companion meals are billed on the admission."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

from shifa.support.kitchen import admitted_patients, patient_line, production, regular_diet, ward_name


class MealSheet(Document):
	def autoname(self):
		abbr = frappe.get_cached_value("Company", self.company, "abbr") if self.company else ""
		self.name = " ".join(x for x in (str(self.meal_date), self.meal, abbr) if x)

	def validate(self):
		if not self.company:
			self.company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value(
				"Global Defaults", "default_company"
			)
		filters = {"meal_date": self.meal_date, "meal": self.meal, "company": self.company}
		if not self.is_new():
			filters["name"] = ("!=", self.name)
		other = frappe.db.get_value("Meal Sheet", filters)
		if other:
			frappe.throw(_("This meal sheet already exists: {0}").format(other))
		for line in self.patients:
			line.is_npo = cint(frappe.db.get_value("Diet Type", line.diet_type, "is_npo")) if line.diet_type else 0
		self.patients.sort(key=lambda l: (ward_name(l.ward), l.bed or "", l.patient_name or ""))
		for i, line in enumerate(self.patients, 1):
			line.idx = i
		self.set_counts()
		self.refuse_changing_billed_meals()

	def refuse_changing_billed_meals(self):
		before = self.get_doc_before_save()
		if not before:
			return
		old = {l.name: l for l in before.patients}
		for line in self.patients:
			was = old.get(line.name)
			if was and was.invoiced and (cint(was.companion_meals) != cint(line.companion_meals) or not line.delivered):
				frappe.throw(_("The companion meals of {0} are already billed.").format(line.patient_name))
		kept = {l.name for l in self.patients}
		if any(l.invoiced and l.name not in kept for l in before.patients):
			frappe.throw(_("Billed companion meals cannot be removed from the sheet."))

	def set_counts(self):
		served = [l for l in self.patients if not l.is_npo]
		self.meal_count = len(served)
		self.npo_count = len(self.patients) - len(served)
		self.companion_count = sum(cint(l.companion_meals) for l in self.patients)
		lines = [f"{diet}: {count}" for diet, count in production(self.patients)]
		if self.companion_count:
			lines.append(_("Companion Meals") + f": {self.companion_count}")
		self.production_summary = "\n".join(lines)

	def load_patients(self):
		"""Add the admitted patients not on the sheet, refresh the diets of those on it, and drop the
		discharged ones."""
		if self.status != "To Prepare":
			frappe.throw(_("The sheet {0} is already prepared.").format(self.name))
		default = regular_diet()
		records = {r.name: r for r in admitted_patients(self.company)}
		kept = []
		for line in self.patients:
			record = records.pop(line.inpatient_record, None)
			if not record:
				continue
			fresh = patient_line(record, default)
			for field in ("ward", "bed", "diet_type", "is_npo", "instructions", "allergies", "companion_meals"):
				line.set(field, fresh[field])
			kept.append(line)
		self.set("patients", kept)
		for record in records.values():
			self.append("patients", patient_line(record, default))

	@frappe.whitelist()
	def generate(self):
		self.check_permission("write")
		self.load_patients()
		self.save()
		return len(self.patients)

	@frappe.whitelist()
	def mark_prepared(self):
		self.check_permission("write")
		self.status = "Prepared"
		self.save()
		return self.status

	@frappe.whitelist()
	def confirm_delivery(self, ward: str | None = None):
		"""The ward received its meals (every ward when none is given)."""
		self.check_permission("write")
		if self.status == "To Prepare":
			frappe.throw(_("Mark the meals prepared first."))
		for line in self.patients:
			if not line.is_npo and (not ward or line.ward == ward):
				line.delivered = 1
		if all(line.delivered for line in self.patients if not line.is_npo):
			self.status = "Delivered"
		self.save()
		return self.status

