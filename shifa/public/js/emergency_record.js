// A wristband for every emergency patient, printed as soon as they are registered.
frappe.ui.form.on("Emergency Record", {
	refresh(frm) {
		add_identify_button(frm);
		shifa.show_clearance(frm, ["Registered", "Triaged", "In Treatment", "Awaiting Disposition"]);
		if (frm.is_new() || !frm.doc.patient || ["Closed", "Cancelled"].includes(frm.doc.status)) return;
		frm.add_custom_button(__("Print Wristband"), () => shifa.print_wristband(frm.doc.patient));
	},
});

// Healthcare's "Identify Patient" (merge the unidentified file into the real one) sits under
// Actions, where staff did not find it. Show it as a highlighted button while the patient is unknown.
function add_identify_button(frm) {
	if (frm.is_new() || !(frm.doc.patient || "").startsWith("ER-")) return;
	const label = __("Identify Patient");
	const item = frm.page.wrapper.find(`.dropdown-item[data-label="${encodeURIComponent(label)}"]`).first();
	if (!item.length) return;
	frm.add_custom_button(label, () => item.trigger("click")).addClass("btn-primary");
}
