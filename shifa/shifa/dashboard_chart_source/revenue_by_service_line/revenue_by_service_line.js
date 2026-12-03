frappe.provide("frappe.dashboards.chart_sources");

frappe.dashboards.chart_sources["Revenue by Service Line"] = {
	method: "shifa.shifa.dashboard_chart_source.revenue_by_service_line.revenue_by_service_line.get",
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company") },
	],
};
