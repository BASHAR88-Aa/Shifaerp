// Physiotherapy on Marley's therapy plan: record a missed session, and see the pain at the first
// and last sessions.
frappe.ui.form.on("Therapy Plan", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.status === "Completed" || frm.doc.status === "Cancelled") return;
		if (frm.doc.shifa_first_pain || frm.doc.shifa_last_pain) {
			frm.dashboard.add_comment(
				__("Pain: {0}/10 at the first session, {1}/10 at the last", [frm.doc.shifa_first_pain || 0, frm.doc.shifa_last_pain || 0]),
				frm.doc.shifa_last_pain < frm.doc.shifa_first_pain ? "green" : "orange",
				true
			);
		}
		frm.add_custom_button(__("Missed Session"), () => {
			frappe.prompt(
				[
					{ fieldname: "missed_date", fieldtype: "Date", label: __("Date"), default: frappe.datetime.get_today(), reqd: 1 },
					{ fieldname: "therapy_type", fieldtype: "Select", label: __("Therapy Type"), options: [...new Set((frm.doc.therapy_plan_details || []).map((d) => d.therapy_type))] },
					{ fieldname: "reason", fieldtype: "Data", label: __("Reason") },
				],
				(values) =>
					frappe.call("shifa.specialty.physiotherapy.record_missed_session", { therapy_plan: frm.doc.name, ...values }).then(() => frm.reload_doc()),
				__("Missed Session")
			);
		});
	},
});
