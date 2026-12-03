"""A dollar cash box next to the dinar one: Iraqi patients pay in either currency."""

import frappe

USD_MODE_OF_PAYMENT = "نقد دولار"
USD_CASH_ACCOUNT_NAME = "صندوق الدولار"


def setup_usd_cash():
	if not frappe.db.exists("Currency", "USD"):
		return
	if not frappe.db.exists("Mode of Payment", USD_MODE_OF_PAYMENT):
		frappe.get_doc(
			{"doctype": "Mode of Payment", "mode_of_payment": USD_MODE_OF_PAYMENT, "type": "Cash", "enabled": 1}
		).insert(ignore_permissions=True)
	mop = frappe.get_doc("Mode of Payment", USD_MODE_OF_PAYMENT)

	changed = False
	for company in frappe.get_all("Company", pluck="name"):
		account = usd_cash_account(company)
		if account and not any(row.company == company for row in mop.accounts):
			mop.append("accounts", {"company": company, "default_account": account})
			changed = True
	if changed:
		mop.save(ignore_permissions=True)


def usd_cash_account(company):
	existing = frappe.db.get_value(
		"Account", {"company": company, "account_type": "Cash", "account_currency": "USD", "is_group": 0}, "name"
	)
	if existing:
		return existing
	parent = frappe.db.get_value(
		"Account", {"company": company, "account_type": "Cash", "is_group": 1}, "name"
	) or frappe.db.get_value("Account", {"company": company, "account_type": "Cash", "is_group": 0}, "parent_account")
	if not parent:
		return None
	return (
		frappe.get_doc(
			{
				"doctype": "Account",
				"account_name": USD_CASH_ACCOUNT_NAME,
				"parent_account": parent,
				"company": company,
				"account_type": "Cash",
				"account_currency": "USD",
				"is_group": 0,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)
