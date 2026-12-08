"""A hospital's store layout: one main store feeding the pharmacy and each department."""

import frappe

GROUP = "مخازن المستشفى"
STORES = [
	"المخزن الرئيسي",
	"الصيدلية الداخلية",
	"مخزن المختبر",
	"مخزن صالة العمليات",
	"مخزن الطوارئ",
	"مخزن الردهات",
]


PHARMACY = "الصيدلية الداخلية"


def pharmacy_warehouse(company):
	"""The pharmacy store, where a doctor's prescription is dispensed from."""
	abbr = frappe.get_cached_value("Company", company, "abbr") if company else None
	name = f"{PHARMACY} - {abbr}" if abbr else None
	return name if name and frappe.db.exists("Warehouse", name) else None


def hospital_stores(company):
	"""The hospital's own stores (main store, pharmacy, department stores) of the company."""
	abbr = frappe.get_cached_value("Company", company, "abbr") if company else None
	if not abbr:
		return set()
	return set(frappe.get_all("Warehouse", filters={"parent_warehouse": f"{GROUP} - {abbr}"}, pluck="name"))


def setup_hospital_stores():
	for company in frappe.get_all("Company", pluck="name"):
		create_stores(company)


def create_stores(company):
	abbr = frappe.get_cached_value("Company", company, "abbr")
	root = frappe.db.get_value("Warehouse", {"company": company, "is_group": 1, "parent_warehouse": ("in", ("", None))})
	if not root:
		return
	group = _ensure(GROUP, company, abbr, root, is_group=1)
	for store in STORES:
		_ensure(store, company, abbr, group)


def _ensure(warehouse_name, company, abbr, parent, is_group=0):
	name = f"{warehouse_name} - {abbr}"
	if frappe.db.exists("Warehouse", name):
		return name
	return (
		frappe.get_doc(
			{
				"doctype": "Warehouse",
				"warehouse_name": warehouse_name,
				"company": company,
				"parent_warehouse": parent,
				"is_group": is_group,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)
