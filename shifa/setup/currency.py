"""Relabel a site whose company was set up on the wrong currency.

The setup wizard could leave the company on ALL (the Albanian lek). Every amount staff typed was
meant in dinars, so the fix is a relabel, not a conversion: each currency field that says the
wrong currency says IQD instead, invoices and ledger entries included, and the numbers stay.

Run it by hand, once, on such a site (it is not a patch, since it rewrites posted entries):
    bench --site <site> execute shifa.setup.currency.relabel_currency --args "['ALL']"
"""

import frappe

from shifa.setup.install import BASE_CURRENCY


def relabel_currency(old_currency, new_currency=BASE_CURRENCY):
	if not old_currency or old_currency == new_currency:
		return {}
	if not frappe.db.exists("Currency", new_currency):
		frappe.throw(f"Currency {new_currency} does not exist")
	changed = {}
	for doctype, fieldname in _currency_fields():
		if frappe.get_meta(doctype).issingle:
			if frappe.db.get_single_value(doctype, fieldname) == old_currency:
				frappe.db.set_single_value(doctype, fieldname, new_currency)
				changed[f"{doctype}.{fieldname}"] = 1
			continue
		table = frappe.qb.DocType(doctype)
		count = frappe.db.count(doctype, {fieldname: old_currency})
		if count:
			frappe.qb.update(table).set(table[fieldname], new_currency).where(
				table[fieldname] == old_currency
			).run()
			changed[f"{doctype}.{fieldname}"] = count
	# A rate from the old currency to the new one is now a rate from dinars to dinars.
	frappe.db.delete("Currency Exchange", {"from_currency": new_currency, "to_currency": new_currency})
	frappe.db.set_single_value("Global Defaults", "default_currency", new_currency)
	frappe.db.set_default("currency", new_currency)
	frappe.db.commit()
	frappe.clear_cache()
	for key, count in changed.items():
		print(f"{key}: {count}")
	return changed


def _currency_fields():
	fields = set()
	for source in ("DocField", "Custom Field"):
		parent = "parent" if source == "DocField" else "dt"
		for row in frappe.get_all(
			source,
			filters={"fieldtype": "Link", "options": "Currency"},
			fields=[f"{parent} as doctype", "fieldname"],
		):
			fields.add((row.doctype, row.fieldname))
	return sorted(
		(doctype, fieldname)
		for doctype, fieldname in fields
		if frappe.db.exists("DocType", doctype)
		and not frappe.get_meta(doctype).is_virtual
		and (frappe.get_meta(doctype).issingle or frappe.db.has_column(doctype, fieldname))
	)
