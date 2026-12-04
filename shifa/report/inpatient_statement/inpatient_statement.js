frappe.query_reports["Inpatient Statement"] = {
	filters: [
		{
			fieldname: "inpatient_record",
			label: __("Inpatient Record"),
			fieldtype: "Link",
			options: "Inpatient Record",
			reqd: 1,
		},
	],
};
