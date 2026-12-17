// Patients in intensive care beds now, with their last flowsheet reading. Critical values show red.
frappe.query_reports["ICU Board"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
		},
		{
			fieldname: "ward",
			label: __("Ward"),
			fieldtype: "Link",
			options: "Healthcare Service Unit",
			get_query: () => ({ filters: { is_group: 1 } }),
		},
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (!data) return value;
		if (column.fieldname === "critical_reason" && data.is_critical) return `<span style="color:var(--red-600);font-weight:600">${value}</span>`;
		if (column.fieldname === "ventilation" && data.on_ventilator) return `<span style="color:var(--orange-600);font-weight:600">${value}</span>`;
		if (column.fieldname === "sofa" && data.sofa >= 11) return `<span style="color:var(--red-600);font-weight:600">${value}</span>`;
		return value;
	},
	onload(report) {
		report.page.add_inner_button(__("New Flowsheet Reading"), () => frappe.new_doc("ICU Flowsheet"));
		// the board is watched at the nurses' station: refresh every 5 minutes
		setInterval(() => {
			if (frappe.get_route_str() === "query-report/ICU Board") report.refresh();
		}, 5 * 60 * 1000);
	},
};
