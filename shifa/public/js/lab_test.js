// Point out results outside the normal range at the top of the lab test, the same H / L marks
// the printed report carries.
frappe.ui.form.on("Lab Test", {
	refresh(frm) {
		show_abnormal_results(frm);
		add_approval_buttons(frm);
	},
});

// A submitted result waits for the lab head's approval before the patient sees it on the portal.
// Healthcare offers Approve only under its print-restriction setting, and tucks it into the Actions
// menu, so a submitted test stayed "ready for approval" with no way to approve it.
function add_approval_buttons(frm) {
	frm.remove_custom_button(__("Approve"), __("Actions"));
	frm.remove_custom_button(__("Reject"), __("Actions"));
	if (frm.doc.docstatus !== 1 || frm.doc.status !== "Completed") return;
	if (!frappe.user.has_role("LabTest Approver")) return;
	const set_status = (status) =>
		frappe
			.call("healthcare.healthcare.doctype.lab_test.lab_test.update_status", { status, name: frm.doc.name })
			.then(() => frm.reload_doc());
	frm.add_custom_button(__("Approve Result"), () => set_status("Approved")).addClass("btn-primary");
	frm.add_custom_button(__("Reject Result"), () =>
		frappe.confirm(__("Reject this result?"), () => set_status("Rejected"))
	);
}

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
