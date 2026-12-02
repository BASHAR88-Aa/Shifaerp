frappe.query_reports["Doctor Shares"] = {
	filters: [
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.month_start(), reqd: 1 },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
		},
		{ fieldname: "practitioner", label: __("Practitioner"), fieldtype: "Link", options: "Healthcare Practitioner" },
		{ fieldname: "group_by_practitioner", label: __("Totals per Doctor"), fieldtype: "Check", default: 1 },
	],
	onload(report) {
		if (!frappe.model.can_create("Additional Salary")) return;
		report.page.add_inner_button(__("Post to Payroll"), () => {
			const f = report.get_values();
			if (!f || !f.company) {
				frappe.msgprint(__("Choose a company first"));
				return;
			}
			frappe.confirm(__("Add each employed doctor's share for this period to their next salary slip?"), () => {
				frappe
					.call({
						method: "shifa.hr.payroll.post_doctor_shares",
						args: { company: f.company, from_date: f.from_date, to_date: f.to_date },
						freeze: true,
					})
					.then((r) => {
						const lines = [__("Posted: {0}", [r.message.created.length])];
						(r.message.skipped || []).forEach((s) =>
							lines.push(`${frappe.utils.escape_html(s.name)}: ${frappe.utils.escape_html(s.reason)}`)
						);
						frappe.msgprint(lines.join("<br>"), __("Payroll"));
					});
			});
		});
	},
};
