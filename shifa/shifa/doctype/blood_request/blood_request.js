// Send, Select Units (compatible, first expiry first), crossmatch in the table, Issue, Cancel.
frappe.ui.form.on("Blood Request", {
	setup(frm) {
		frm.set_query("consent", () => ({ filters: { patient: frm.doc.patient, consent_type: "Blood Transfusion", docstatus: 1 } }));
		frm.set_query("inpatient_record", () => ({ filters: { patient: frm.doc.patient } }));
		frm.set_query("emergency_record", () => ({ filters: { patient: frm.doc.patient } }));
		frm.set_query("blood_unit", "crossmatches", () => ({ filters: { status: "Available", component: frm.doc.component } }));
	},
	refresh(frm) {
		if (frm.doc.urgency === "Emergency (uncrossmatched)" && !["Transfused", "Cancelled"].includes(frm.doc.status)) {
			frm.dashboard.set_headline_alert(__("Emergency (uncrossmatched)"), "red");
		}
		if (frm.is_new()) return;
		const run = (method) => (frm.is_dirty() ? frm.save() : Promise.resolve()).then(() => frm.call(method)).then(() => frm.reload_doc());
		const open = ["Draft", "Requested", "Crossmatched"].includes(frm.doc.status);
		if (frm.doc.status === "Draft") frm.add_custom_button(__("Send to Blood Bank"), () => run("send_request")).addClass("btn-primary");
		if (open && frappe.model.can_write("Blood Unit")) {
			frm.add_custom_button(__("Select Units"), () => run("select_units"));
			if ((frm.doc.crossmatches || []).length) frm.add_custom_button(__("Issue Units"), () => run("issue")).addClass("btn-primary");
		}
		if (open) frm.add_custom_button(__("Cancel Request"), () => frappe.confirm(__("Cancel this blood request and free its reserved units?"), () => run("cancel_request")));
		frm.add_custom_button(__("Blood Stock"), () => frappe.set_route("query-report", "Blood Stock"));
	},
});
