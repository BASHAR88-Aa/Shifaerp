import frappe
from frappe import _
from frappe.model.document import Document

from shifa.pharmacy.safety import normalise


class DrugInteraction(Document):
	def validate(self):
		self.ingredient_a = (self.ingredient_a or "").strip()
		self.ingredient_b = (self.ingredient_b or "").strip()
		if normalise(self.ingredient_a) == normalise(self.ingredient_b):
			frappe.throw(_("An interaction needs two different ingredients"))
		duplicate = frappe.db.sql(
			"""select name from `tabDrug Interaction`
			where name != %(name)s and (
				(lower(ingredient_a) = %(a)s and lower(ingredient_b) = %(b)s)
				or (lower(ingredient_a) = %(b)s and lower(ingredient_b) = %(a)s))
			limit 1""",
			{"name": self.name or "", "a": normalise(self.ingredient_a), "b": normalise(self.ingredient_b)},
		)
		if duplicate:
			frappe.throw(_("This interaction is already recorded: {0}").format(duplicate[0][0]))
		self.title = f"{self.ingredient_a} + {self.ingredient_b}"
