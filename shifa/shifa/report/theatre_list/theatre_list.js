// The day's theatre list, to print for the theatre door and the wards.
frappe.query_reports["Theatre List"] = {
	filters: [
		{ fieldname: "date", label: __("Date"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{
			fieldname: "operating_room",
			label: __("Operating Room"),
			fieldtype: "Link",
			options: "Healthcare Service Unit",
			get_query: () => ({ filters: { is_group: 0 } }),
		},
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && column.fieldname === "urgency" && data.urgency && data.urgency !== __("Elective")) {
			return `<span style="color:var(--red-600);font-weight:600">${value}</span>`;
		}
		return value;
	},
};
