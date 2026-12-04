"""Hospital HR masters: departments, jobs, shifts, Iraqi holidays, leave types and a payroll structure.

Everything here is idempotent: it creates what is missing and never overwrites what the hospital edited."""

import frappe
from frappe.utils import add_days, flt, getdate, nowdate

from shifa.hr.payroll import DOCTOR_SHARE_COMPONENT, ON_CALL_COMPONENT

DEPARTMENTS = [
	"الطوارئ",
	"الباطنية",
	"الجراحة العامة",
	"النسائية والتوليد",
	"الأطفال",
	"العناية المركزة",
	"صالة العمليات",
	"المختبر",
	"الأشعة",
	"الصيدلية",
	"التمريض",
	"الاستقبال والحسابات",
	"الإدارة",
	"الخدمات والصيانة",
]

DESIGNATIONS = [
	"طبيب استشاري",
	"طبيب اختصاص",
	"طبيب مقيم",
	"ممرض",
	"صيدلاني",
	"فني مختبر",
	"فني أشعة",
	"محاسب",
	"موظف استقبال",
	"عامل خدمة",
	"مدير إداري",
]

# (name, start, end)
SHIFTS = [
	("دوام صباحي", "08:00:00", "14:00:00"),
	("دوام مسائي", "14:00:00", "20:00:00"),
	("دوام ليلي", "20:00:00", "08:00:00"),
]

# Fixed-date official holidays (month, day, name). Islamic holidays follow the moon
# and are added by the hospital each year once announced.
FIXED_HOLIDAYS = [
	(1, 1, "رأس السنة الميلادية"),
	(1, 6, "عيد الجيش"),
	(3, 21, "عيد نوروز"),
	(5, 1, "عيد العمال"),
	(7, 14, "ذكرى ثورة 14 تموز"),
	(10, 3, "اليوم الوطني"),
	(12, 25, "عيد الميلاد"),
]
WEEKLY_OFF = "Friday"

# (name, max days per year, carry forward, without pay). Defaults for the hospital to adjust.
LEAVE_TYPES = [
	("إجازة اعتيادية", 21, 1, 0),
	("إجازة مرضية", 30, 0, 0),
	("إجازة أمومة", 98, 0, 0),
	("إجازة بدون راتب", 0, 0, 1),
]

BASIC = "الراتب الأساسي"
EMPLOYEE_SS = "الضمان الاجتماعي - حصة الموظف"
EMPLOYER_SS = "الضمان الاجتماعي - حصة المستشفى"
INCOME_TAX = "ضريبة الدخل"
HAZARD = "مخصصات الخطورة"
TRANSPORT = "مخصصات النقل"
ABSENCE = "استقطاع غياب"

# (name, abbr, type, depends on payment days)
COMPONENTS = [
	(BASIC, "BS", "Earning", 1),
	(HAZARD, "HZ", "Earning", 1),
	(TRANSPORT, "TR", "Earning", 1),
	(ON_CALL_COMPONENT, "OC", "Earning", 0),
	(DOCTOR_SHARE_COMPONENT, "DS", "Earning", 0),
	(EMPLOYEE_SS, "SSE", "Deduction", 0),
	(INCOME_TAX, "IT", "Deduction", 0),
	(ABSENCE, "ABS", "Deduction", 0),
	(EMPLOYER_SS, "SSR", "Employer Contribution", 0),
]

STRUCTURE = "هيكل رواتب المستشفى"
SS_PAYABLE = "الضمان الاجتماعي المستحق"
TAX_PAYABLE = "ضريبة الدخل المستقطعة"
SS_EXPENSE = "مساهمة الضمان الاجتماعي"


def setup_hr():
	if not frappe.db.exists("DocType", "Salary Structure"):
		return
	for designation in DESIGNATIONS:
		if not frappe.db.exists("Designation", designation):
			frappe.get_doc({"doctype": "Designation", "designation_name": designation}).insert(ignore_permissions=True)
	for name, max_days, carry, lwp in LEAVE_TYPES:
		if not frappe.db.exists("Leave Type", name):
			frappe.get_doc(
				{
					"doctype": "Leave Type",
					"leave_type_name": name,
					"max_leaves_allowed": max_days,
					"is_carry_forward": carry,
					"is_lwp": lwp,
				}
			).insert(ignore_permissions=True)
	ensure_holiday_lists()
	for name, start, end in SHIFTS:
		if not frappe.db.exists("Shift Type", name):
			frappe.get_doc({"doctype": "Shift Type", "name": name, "start_time": start, "end_time": end}).insert(
				ignore_permissions=True
			)
	create_components()
	for company in frappe.get_all("Company", pluck="name"):
		create_departments(company)
		set_component_accounts(company)
		create_salary_structure(company)


def create_departments(company):
	root = frappe.db.get_value("Department", {"is_group": 1, "parent_department": ("in", ("", None))})
	for department in DEPARTMENTS:
		if not frappe.db.exists("Department", {"department_name": department, "company": company}):
			frappe.get_doc(
				{"doctype": "Department", "department_name": department, "company": company, "parent_department": root}
			).insert(ignore_permissions=True)


def holiday_list_name(year):
	return f"عطل العراق {year}"


def ensure_holiday_lists():
	"""Keep this year's and next year's lists, and move companies onto the current one.

	Runs monthly from the scheduler, so a new year never starts without a holiday list."""
	year = getdate(nowdate()).year
	for y in (year, year + 1):
		create_holiday_list(y)
	ours = {holiday_list_name(y) for y in range(year - 5, year)}
	for company, current in frappe.get_all("Company", fields=["name", "default_holiday_list"], as_list=True):
		if not current or current in ours:
			frappe.db.set_value("Company", company, "default_holiday_list", holiday_list_name(year))
		for y in (year, year + 1):
			assign_holiday_list(company, y)


def assign_holiday_list(company, year):
	"""HRMS looks holidays up through dated assignments, so each year's list is assigned to the company
	unless the hospital already assigned its own list from that date on."""
	if not frappe.db.exists("DocType", "Holiday List Assignment"):
		return
	start = getdate(f"{year}-01-01")
	if frappe.db.exists(
		"Holiday List Assignment",
		{"applicable_for": "Company", "assigned_to": company, "docstatus": 1, "from_date": (">=", start)},
	):
		return
	frappe.get_doc(
		{
			"doctype": "Holiday List Assignment",
			"applicable_for": "Company",
			"assigned_to": company,
			"holiday_list": holiday_list_name(year),
			"from_date": start,
		}
	).insert(ignore_permissions=True).submit()


def create_holiday_list(year):
	name = holiday_list_name(year)
	if frappe.db.exists("Holiday List", name):
		return name
	start, end = getdate(f"{year}-01-01"), getdate(f"{year}-12-31")
	holidays = {getdate(f"{year}-{m:02d}-{d:02d}"): label for m, d, label in FIXED_HOLIDAYS}
	day = start
	while day <= end:
		if day.strftime("%A") == WEEKLY_OFF:
			holidays.setdefault(day, "عطلة الجمعة")
		day = add_days(day, 1)
	doc = frappe.get_doc(
		{
			"doctype": "Holiday List",
			"holiday_list_name": name,
			"from_date": start,
			"to_date": end,
			"weekly_off": WEEKLY_OFF,
			"holidays": [
				{"holiday_date": d, "description": label, "weekly_off": int(label == "عطلة الجمعة")}
				for d, label in sorted(holidays.items())
			],
		}
	)
	doc.insert(ignore_permissions=True)
	return name


def create_components():
	for name, abbr, kind, depends in COMPONENTS:
		if frappe.db.exists("Salary Component", name):
			continue
		frappe.get_doc(
			{
				"doctype": "Salary Component",
				"salary_component": name,
				"salary_component_abbr": abbr,
				"type": kind,
				"depends_on_payment_days": depends,
				"is_tax_applicable": int(kind == "Earning"),
				"remove_if_zero_valued": 1,
			}
		).insert(ignore_permissions=True)


def set_component_accounts(company):
	salary = _salary_account(company)
	if not salary:
		return
	ss_payable = _ensure_account(company, SS_PAYABLE, _tax_group(company))
	tax_payable = _ensure_account(company, TAX_PAYABLE, _tax_group(company))
	ss_expense = _ensure_account(company, SS_EXPENSE, frappe.db.get_value("Account", salary, "parent_account"))
	accounts = {EMPLOYEE_SS: (ss_payable, None), INCOME_TAX: (tax_payable, None), EMPLOYER_SS: (ss_expense, ss_payable)}
	for name, _abbr, kind, _depends in COMPONENTS:
		account, liability = accounts.get(name, (salary, None))
		if not account:
			continue
		component = frappe.get_doc("Salary Component", name)
		if any(row.company == company for row in component.accounts):
			continue
		component.append("accounts", {"company": company, "account": account, "liability_account": liability})
		component.save(ignore_permissions=True)


def create_salary_structure(company):
	abbr = frappe.get_cached_value("Company", company, "abbr")
	name = f"{STRUCTURE} - {abbr}"
	if frappe.db.exists("Salary Structure", name):
		return name
	employee_rate = flt(frappe.db.get_single_value("Shifa Settings", "employee_social_security_rate") or 5)
	employer_rate = flt(frappe.db.get_single_value("Shifa Settings", "employer_social_security_rate") or 12)

	# HRMS renames an abbreviation that another component already uses, so read the real one.
	abbr_of = dict(frappe.get_all("Salary Component", fields=["name", "salary_component_abbr"], as_list=True))
	basic = abbr_of[BASIC]

	def row(component, formula):
		return {"salary_component": component, "abbr": abbr_of[component], "amount_based_on_formula": 1, "formula": formula}

	doc = frappe.get_doc(
		{
			"doctype": "Salary Structure",
			"name": name,
			"__newname": name,
			"company": company,
			"currency": frappe.get_cached_value("Company", company, "default_currency"),
			"payroll_frequency": "Monthly",
			"is_active": "Yes",
			"earnings": [row(BASIC, "base")],
			"deductions": [row(EMPLOYEE_SS, f"{basic} * {employee_rate / 100:g}")],
			"employer_contributions": [row(EMPLOYER_SS, f"{basic} * {employer_rate / 100:g}")],
		}
	)
	doc.insert(ignore_permissions=True)
	doc.submit()
	return doc.name


def _salary_account(company):
	return frappe.db.get_value(
		"Account", {"company": company, "account_name": "Salary", "is_group": 0}
	) or frappe.db.get_value("Account", {"company": company, "root_type": "Expense", "is_group": 0, "account_name": ("like", "%Salar%")})


def _tax_group(company):
	return frappe.db.get_value("Account", {"company": company, "account_type": "Tax", "is_group": 1}) or frappe.db.get_value(
		"Account", {"company": company, "root_type": "Liability", "is_group": 1, "parent_account": ("is", "set")}
	)


def _ensure_account(company, account_name, parent):
	existing = frappe.db.get_value("Account", {"company": company, "account_name": account_name})
	if existing or not parent:
		return existing
	return (
		frappe.get_doc(
			{"doctype": "Account", "account_name": account_name, "company": company, "parent_account": parent, "is_group": 0}
		)
		.insert(ignore_permissions=True)
		.name
	)
