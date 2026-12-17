"""A pregnancy file: the LMP and the EDD by Naegele's rule, the gestational age as of today, the
obstetric history, risk factors and the antenatal visits with their alerts (shifa.specialty.obstetrics)."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate, today

from shifa.specialty.obstetrics import (
	ONGOING,
	age_in_years,
	gestation,
	gestational_age,
	is_high_risk,
	is_rh_negative,
	naegele,
	trimester,
	visit_alerts,
)

CLOSED_STATUSES = ("Miscarriage", "Closed")


class Pregnancy(Document):
	@property
	def gestational_age(self):
		return gestational_age(self.lmp, today()) if self.status == ONGOING and self.lmp else ""

	@property
	def trimester(self):
		if self.status != ONGOING or not self.lmp:
			return ""
		return _(trimester(gestation(self.lmp, today())[0]))

	@property
	def patient_age(self):
		dob = frappe.db.get_value("Patient", self.patient, "dob") if self.patient else None
		age = age_in_years(dob)
		return "" if age is None else str(age)

	def validate(self):
		sex = frappe.db.get_value("Patient", self.patient, "sex")
		if sex and sex != "Female":
			frappe.throw(_("A pregnancy file is opened for a female patient"))
		if getdate(self.lmp) > getdate(today()):
			frappe.throw(_("The last menstrual period cannot be in the future."))
		if not self.edd or self.has_value_changed("lmp"):
			self.edd = naegele(self.lmp)
		if getdate(self.edd) <= getdate(self.lmp):
			frappe.throw(_("The expected delivery date must be after the LMP."))
		if self.status == ONGOING:
			other = frappe.db.get_value(
				"Pregnancy", {"patient": self.patient, "status": ONGOING, "name": ("!=", self.name or "")}, "name"
			)
			if other:
				frappe.throw(_("{0} already has an ongoing pregnancy ({1}).").format(self.patient_name or self.patient, other))
		if not self.company:
			self.company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value(
				"Global Defaults", "default_company"
			)
		self.rh_negative = 1 if is_rh_negative(self.blood_group) else 0
		self.new_alerts = []
		before = {row.name: row.alert for row in (self.get_doc_before_save() or frappe._dict(visits=[])).visits}
		for row in self.visits:
			weeks, _days = gestation(self.lmp, row.visit_date)
			row.ga_weeks = weeks
			row.gestational_age = gestational_age(self.lmp, row.visit_date)
			if row.systolic_bp and row.diastolic_bp and row.diastolic_bp >= row.systolic_bp:
				frappe.throw(_("Row {0}: the diastolic pressure must be lower than the systolic").format(row.idx))
			row.alert = visit_alerts(row)
			if row.alert and before.get(row.name) != row.alert:
				self.new_alerts.append(row)
		dob = frappe.db.get_value("Patient", self.patient, "dob")
		self.risk_level = "High Risk" if is_high_risk(self, dob) else "Low Risk"

	def on_update(self):
		for row in getattr(self, "new_alerts", []):
			self.add_comment(
				"Info",
				_("Antenatal visit alert ({0} weeks): {1}").format(row.gestational_age, row.alert),
			)

	@frappe.whitelist()
	def set_status(self, status: str):
		"""Miscarriage, Close and Reopen. "Gave Birth" is set by submitting the delivery."""
		if status not in (ONGOING, *CLOSED_STATUSES):
			frappe.throw(_("Invalid status"))
		self.check_permission("write")
		self.status = status
		self.save()
