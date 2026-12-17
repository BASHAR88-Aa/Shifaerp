// Medico-legal emergency cases with their police report, for the police and the courts.
frappe.query_reports["Medico-Legal Register"] = {
	filters: [
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_days(frappe.datetime.get_today(), -30), reqd: 1 },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
		},
		{
			fieldname: "case_type",
			label: __("Case Type"),
			fieldtype: "Select",
			options: ["", "Medical", "Trauma", "Road Traffic Accident", "Assault", "Fall", "Burn", "Poisoning", "Gunshot / Blast Injury", "Obstetric", "Pediatric", "Psychiatric", "Other"].map((v) => ({ value: v, label: __(v) })),
		},
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && column.fieldname === "police_report_number" && !data.police_report_number) {
			return `<span style="color:var(--red-600)">${__("Missing")}</span>`;
		}
		return value;
	},
};
