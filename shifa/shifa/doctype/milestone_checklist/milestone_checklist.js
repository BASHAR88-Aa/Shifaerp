frappe.ui.form.on("Milestone Checklist", {
	refresh(frm) {
		if (frm.doc.delayed_count) {
			frm.dashboard.set_headline_alert(__("{0} delayed milestone(s): refer for assessment", [frm.doc.delayed_count]), "red");
		}
		if (!frm.is_new() && frm.doc.patient) {
			frm.add_custom_button(__("Load Milestones"), () =>
				frappe.call("shifa.specialty.pediatrics.milestone_checklist", { patient: frm.doc.patient }).then(() => frm.reload_doc())
			);
		}
	},
});
