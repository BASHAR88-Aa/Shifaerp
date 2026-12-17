// The dispatcher's board: which ambulance is free, which is out and where. Refreshes every minute.
frappe.query_reports["Ambulance Board"] = {
	filters: [],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (!data || column.fieldname !== "status") return value;
		const colors = { Available: "var(--green-600)", "On Mission": "var(--blue-600)", Maintenance: "var(--orange-600)", "Out of Service": "var(--red-600)" };
		return `<span style="color:${colors[data.status_key] || "inherit"};font-weight:600">${value}</span>`;
	},
	onload(report) {
		report.page.add_inner_button(__("New Ambulance Trip"), () => frappe.new_doc("Ambulance Trip"));
		report.page.add_inner_button(__("Calls Waiting"), () => frappe.set_route("List", "Ambulance Trip", { status: "Call Received" }));
		setInterval(() => {
			if (frappe.get_route_str() === "query-report/Ambulance Board") report.refresh();
		}, 60 * 1000);
	},
};
