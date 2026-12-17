// The monthly statistics for the Ministry of Health; last month by default.
frappe.query_reports["MoH Monthly Statistics"] = {
	filters: [
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			default: frappe.datetime.month_start(frappe.datetime.add_months(frappe.datetime.get_today(), -1)),
			reqd: 1,
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			default: frappe.datetime.month_end(frappe.datetime.add_months(frappe.datetime.get_today(), -1)),
			reqd: 1,
		},
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
		},
	],
	formatter(value, row, column, data, default_formatter) {
		if (column.fieldname === "total" && data && typeof data.total === "number") {
			// counts without decimals, rates with one
			value = Number.isInteger(data.total) ? format_number(data.total, null, 0) : format_number(data.total, null, 1);
		} else {
			value = default_formatter(value, row, column, data);
		}
		if (data && data.bold) return `<b>${value}</b>`;
		return value;
	},
};
