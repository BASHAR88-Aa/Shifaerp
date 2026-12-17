// The dialysis unit's day by machine and shift. Patients on dialysis show orange, completed green,
// missed red. "Create This Week's Sessions" fills the week from the patients' schedules.
frappe.query_reports["Dialysis Board"] = {
	filters: [
		{ fieldname: "date", label: __("Date"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company") },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (!data) return value;
		const colors = { "On Dialysis": "var(--orange-600)", Completed: "var(--green-600)", Missed: "var(--red-600)" };
		const status = data[`${column.fieldname}_status`];
		if (status && colors[status]) return `<span style="color:${colors[status]};font-weight:600">${value}</span>`;
		if (column.fieldname === "machine_status" && !data.machine) return `<span style="color:var(--red-600)">${value}</span>`;
		return value;
	},
	onload(report) {
		report.page.add_inner_button(__("Create This Week's Sessions"), () =>
			frappe.call("shifa.specialty.dialysis.generate_week", { start: report.get_filter_value("date") }).then(({ message }) => {
				frappe.show_alert({ message: __("{0} dialysis sessions created for the coming week.", [(message || []).length]), indicator: "green" });
				report.refresh();
			})
		);
		report.page.add_inner_button(__("New Dialysis Session"), () => frappe.new_doc("Dialysis Session", { session_date: report.get_filter_value("date") }));
		setInterval(() => {
			if (frappe.get_route_str() === "query-report/Dialysis Board") report.refresh();
		}, 5 * 60 * 1000);
	},
};
