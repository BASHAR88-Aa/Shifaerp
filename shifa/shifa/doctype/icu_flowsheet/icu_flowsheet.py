"""One reading of an ICU patient's hourly flowsheet: haemodynamics, respiration and ventilator
settings, GCS, fluids and infusions. MAP and the GCS total are computed; a reading out of the safe
range is marked critical and the admission's doctor is told (shifa.inpatient.icu)."""

import frappe
from frappe import _
from frappe.model.document import Document

from shifa.inpatient.icu import (
	OPEN_ADMISSION,
	critical_reasons,
	current_bed,
	gcs_total,
	mean_arterial_pressure,
	notify_critical,
	sync_ventilator_days,
)


class ICUFlowsheet(Document):
	def validate(self):
		if self.is_new() or self.has_value_changed("inpatient_record"):
			status = frappe.db.get_value("Inpatient Record", self.inpatient_record, "status")
			if status not in OPEN_ADMISSION:
				frappe.throw(_("ICU readings are recorded only for an admitted patient ({0} is {1})").format(
					self.inpatient_record, _(status or "")
				))
			self.service_unit = current_bed(self.inpatient_record)
		if self.is_new():
			self.recorded_by = frappe.session.user
		if self.systolic_bp and self.diastolic_bp and self.diastolic_bp >= self.systolic_bp:
			frappe.throw(_("The diastolic pressure must be lower than the systolic"))
		if self.fio2 and not 21 <= self.fio2 <= 100:
			frappe.throw(_("FiO2 must be between 21 and 100 %"))
		if self.spo2 and self.spo2 > 100:
			frappe.throw(_("SpO2 cannot be above 100 %"))
		self.mean_arterial_pressure = mean_arterial_pressure(self.systolic_bp, self.diastolic_bp)
		self.gcs_total = gcs_total(self.gcs_eye, self.gcs_verbal, self.gcs_motor)
		reasons = critical_reasons(self)
		self.is_critical = 1 if reasons else 0
		self.critical_reason = ", ".join(reasons)

	def after_insert(self):
		if self.is_critical:
			notify_critical(self)

	def on_update(self):
		sync_ventilator_days(self.inpatient_record)
		before = self.get_doc_before_save()
		if before and before.inpatient_record != self.inpatient_record:
			sync_ventilator_days(before.inpatient_record)

	def after_delete(self):
		sync_ventilator_days(self.inpatient_record)
