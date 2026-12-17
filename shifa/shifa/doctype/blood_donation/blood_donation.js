// Release Units once the five screening tests are in; a reactive one discards the donation.
frappe.ui.form.on("Blood Donation", {
	setup(frm) {
		frm.set_query("donor", () => ({ filters: { permanently_deferred: 0 } }));
	},
	refresh(frm) {
		const reactive = ["hiv_result", "hbv_result", "hcv_result", "syphilis_result", "malaria_result"].some((f) => frm.doc[f] === "Reactive");
		if (reactive) frm.dashboard.set_headline_alert(__("Reactive screening test"), "red");
		if (frm.is_new() || frm.doc.status !== "Collected") return;
		const run = (method) => frm.call(method).then(() => frm.reload_doc());
		frm.add_custom_button(__("Release Units"), () => (frm.is_dirty() ? frm.save().then(() => run("release")) : run("release"))).addClass("btn-primary");
		frm.add_custom_button(__("Cancel Donation"), () => frappe.confirm(__("Cancel this donation and discard its bag?"), () => run("cancel_donation")));
	},
});
