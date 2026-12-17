// Who is working now, by department and job, from the duty rosters and the on-call duties.
frappe.query_reports["On Duty Now"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
		},
		{ fieldname: "department", label: __("Department"), fieldtype: "Link", options: "Department" },
		{ fieldname: "designation", label: __("Designation"), fieldtype: "Link", options: "Designation" },
		{ fieldname: "at", label: __("At"), fieldtype: "Datetime", description: __("Leave empty for now") },
	],
	onload(report) {
		// shown at the reception: refresh every 5 minutes
		setInterval(() => {
			if (frappe.get_route_str() === "query-report/On Duty Now") report.refresh();
		}, 5 * 60 * 1000);
	},
};
