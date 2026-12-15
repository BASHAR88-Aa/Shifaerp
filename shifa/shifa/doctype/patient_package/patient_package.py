import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class PatientPackage(Document):
	def validate(self):
		if flt(self.price) <= 0:
			frappe.throw(_("Agreed Price must be more than zero"))
		if not self.company:
			self.company = frappe.defaults.get_user_default("Company") or frappe.db.get_value("Company", {}, "name")
		if self.inpatient_record:
			if frappe.db.get_value("Inpatient Record", self.inpatient_record, "patient") != self.patient:
				frappe.throw(_("The admission belongs to another patient"))
			other = frappe.db.exists(
				"Patient Package",
				{"inpatient_record": self.inpatient_record, "name": ("!=", self.name), "status": ("!=", "Cancelled")},
			)
			if other:
				frappe.throw(_("This admission already has a package: {0}").format(other))
		if self.status != "Cancelled":
			self.status = "Billed" if self.invoiced else ("Active" if self.inpatient_record else "Quoted")

	def on_trash(self):
		if self.invoiced:
			frappe.throw(_("A billed package cannot be deleted"))


@frappe.whitelist()
def cancel_package(name: str) -> None:
	doc = frappe.get_doc("Patient Package", name)
	doc.check_permission("write")
	if doc.invoiced:
		frappe.throw(_("A billed package cannot be cancelled. Cancel its invoice first."))
	doc.status = "Cancelled"
	doc.save()
