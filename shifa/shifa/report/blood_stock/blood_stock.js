// Units on the shelf by blood group and component; a group with no unit of a component shows red.
frappe.query_reports["Blood Stock"] = {
	filters: [{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company") }],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && column.fieldtype === "Int" && column.fieldname !== "expiring" && !data[column.fieldname]) return `<span style="color:var(--red-600)">${value}</span>`;
		if (data && column.fieldname === "expiring" && data.expiring) return `<span style="color:var(--orange-600);font-weight:600">${value}</span>`;
		return value;
	},
	onload(report) {
		report.page.add_inner_button(__("Blood Units"), () => frappe.set_route("List", "Blood Unit", { status: "Available" }));
		report.page.add_inner_button(__("Blood Requests"), () => frappe.set_route("List", "Blood Request"));
	},
};
