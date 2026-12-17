// What the kitchen cooks for a day: meals of each diet for breakfast, lunch, dinner and snacks.
frappe.query_reports["Kitchen Production"] = {
	filters: [
		{ fieldname: "date", label: __("Date"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company") },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && data.npo && column.fieldname === "diet_type") return `<span style="color:var(--orange-600)">${value}</span>`;
		return value;
	},
	onload(report) {
		report.page.add_inner_button(__("Meal Sheets"), () => frappe.set_route("List", "Meal Sheet", { meal_date: report.get_filter_value("date") }));
	},
};
