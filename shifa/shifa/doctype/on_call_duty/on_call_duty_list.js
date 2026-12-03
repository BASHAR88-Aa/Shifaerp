frappe.listview_settings["On Call Duty"] = {
	add_fields: ["additional_salary"],
	get_indicator(doc) {
		if (doc.docstatus === 1 && doc.additional_salary) return [__("In Payroll"), "green", "additional_salary,is,set"];
		if (doc.docstatus === 1) return [__("Not Posted"), "orange", "docstatus,=,1|additional_salary,is,not set"];
	},
	onload(listview) {
		listview.page.add_inner_button(__("Post to Payroll"), () => shifa_post_on_call(listview));
	},
};

function shifa_post_on_call(listview) {
	const d = new frappe.ui.Dialog({
		title: __("Post On-Call Duties to Payroll"),
		fields: [
			{ fieldname: "company", fieldtype: "Link", options: "Company", label: __("Company"), reqd: 1, default: frappe.defaults.get_user_default("Company") },
			{ fieldname: "from_date", fieldtype: "Date", label: __("From Date"), reqd: 1, default: frappe.datetime.month_start() },
			{ fieldname: "to_date", fieldtype: "Date", label: __("To Date"), reqd: 1, default: frappe.datetime.month_end() },
			{ fieldname: "payroll_date", fieldtype: "Date", label: __("Payroll Date"), description: __("The salary slip month the pay is added to. Defaults to To Date.") },
		],
		primary_action_label: __("Post"),
		primary_action(values) {
			frappe.call({ method: "shifa.hr.payroll.post_on_call_duties", args: values, freeze: true }).then((r) => {
				d.hide();
				shifa_show_posting(r.message);
				listview.refresh();
			});
		},
	});
	d.show();
}

function shifa_show_posting(result) {
	const lines = [__("Posted: {0}", [result.created.length])];
	(result.skipped || []).forEach((s) => lines.push(`${frappe.utils.escape_html(s.name)}: ${frappe.utils.escape_html(s.reason)}`));
	frappe.msgprint(lines.join("<br>"), __("Payroll"));
}
