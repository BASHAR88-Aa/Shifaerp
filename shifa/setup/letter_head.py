"""A letterhead with the hospital's name (and logo, once one is uploaded), so printed lab results
and invoices do not go out with an empty header. A hospital that designs its own keeps it."""

import frappe

LETTER_HEAD = "ترويسة المستشفى"


def setup_letter_head():
	if frappe.db.exists("Letter Head", {"is_default": 1}):
		return
	company = frappe.db.get_single_value("Global Defaults", "default_company") or frappe.db.get_value("Company", {}, "name")
	if not company:
		return
	logo = frappe.db.get_value("Company", company, "company_logo") or frappe.db.get_single_value(
		"Website Settings", "app_logo"
	)
	logo_html = f'<img src="{logo}" style="max-height:64px">' if logo else ""
	content = f"""
<table style="width:100%; direction:rtl; border-bottom:2px solid #0f766e; margin-bottom:8px">
  <tr>
    <td style="vertical-align:middle">
      <div style="font-size:20px; font-weight:700; color:#0f766e">{frappe.utils.escape_html(company)}</div>
    </td>
    <td style="text-align:left; vertical-align:middle">{logo_html}</td>
  </tr>
</table>"""
	if frappe.db.exists("Letter Head", LETTER_HEAD):
		doc = frappe.get_doc("Letter Head", LETTER_HEAD)
	else:
		doc = frappe.new_doc("Letter Head")
		doc.letter_head_name = LETTER_HEAD
	doc.source = "HTML"
	doc.content = content
	doc.is_default = 1
	doc.save(ignore_permissions=True)
