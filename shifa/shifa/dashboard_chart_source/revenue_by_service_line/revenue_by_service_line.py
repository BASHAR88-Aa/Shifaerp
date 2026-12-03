import frappe
from frappe import _
from frappe.utils import get_first_day, nowdate
from frappe.utils.dashboard import cache_source

from shifa.management import revenue_by_service_line


@frappe.whitelist()
@cache_source
def get(
	chart_name=None, chart=None, no_cache=None, filters=None, from_date=None, to_date=None,
	timespan=None, time_interval=None, heatmap_year=None,
):
	"""This month's revenue split by service line."""
	frappe.has_permission("Sales Invoice", "read", throw=True)
	filters = frappe.parse_json(filters) or {}
	company = filters.get("company") or frappe.defaults.get_user_default("Company") or frappe.db.get_value("Company", {})
	lines = [line for line in revenue_by_service_line(company, get_first_day(nowdate()), nowdate()) if line.amount]
	return {
		"labels": [_(line.line) for line in lines],
		"datasets": [{"name": _("Revenue"), "values": [line.amount for line in lines]}],
	}
