// Point out results outside the normal range at the top of the lab test, the same H / L marks
// the printed report carries.
frappe.ui.form.on("Lab Test", {
	refresh(frm) {
		show_abnormal_results(frm);
	},
});

frappe.ui.form.on("Normal Test Result", {
	result_value(frm) {
		show_abnormal_results(frm);
	},
});

function show_abnormal_results(frm) {
	const rows = (frm.doc.normal_test_items || []).filter((row) => row.result_value && row.normal_range);
	if (!rows.length) return frm.dashboard.clear_headline();
	frappe
		.call("shifa.laboratory.flags.result_flags", { rows: rows.map((row) => [row.result_value, row.normal_range]) })
		.then(({ message }) => {
			const abnormal = rows
				.map((row, i) => ({ row, flag: message[i] }))
				.filter(({ flag }) => flag)
				.map(
					({ row, flag }) =>
						`<b>${frappe.utils.escape_html(row.lab_test_name || row.lab_test_event || "")}</b> ` +
						`<bdi dir="ltr">${frappe.utils.escape_html(row.result_value)}</bdi> ${flag === "H" ? __("High") : __("Low")} ` +
						`(<bdi dir="ltr">${frappe.utils.escape_html(row.normal_range)}</bdi>)`
				);
			if (abnormal.length) {
				frm.dashboard.set_headline_alert(
					`${__("Outside the normal range")}: ${abnormal.join(" · ")}`,
					"red"
				);
			} else {
				frm.dashboard.clear_headline();
			}
		});
}
