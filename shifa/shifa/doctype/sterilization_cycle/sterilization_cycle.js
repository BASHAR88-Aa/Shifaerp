// Release the cycle once the indicators are read. Only washed and packed sets of the sterilizer's
// method can be loaded.
frappe.ui.form.on("Sterilization Cycle", {
	setup(frm) {
		frm.set_query("instrument_set", "sets", () => ({
			filters: { status: "Washed and Packed", disabled: 0, sterilization_method: frm.doc.sterilization_method || undefined },
		}));
	},
	refresh(frm) {
		if (frm.doc.status === "Recalled") frm.dashboard.set_headline_alert(__("Recalled"), "red");
		if (frm.doc.status === "Failed") frm.dashboard.set_headline_alert(__("Failed"), "red");
		if (frm.is_new() || frm.doc.status !== "Being Loaded") return;
		frm.add_custom_button(__("Release Cycle"), () =>
			(frm.is_dirty() ? frm.save() : Promise.resolve()).then(() => frm.call("release")).then(() => frm.reload_doc())
		).addClass("btn-primary");
	},
});
