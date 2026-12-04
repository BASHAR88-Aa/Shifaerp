// A wristband for every emergency patient, printed as soon as they are registered.
frappe.ui.form.on("Emergency Record", {
	refresh(frm) {
		if (frm.is_new() || !frm.doc.patient || ["Closed", "Cancelled"].includes(frm.doc.status)) return;
		frm.add_custom_button(__("Print Wristband"), () => shifa.print_wristband(frm.doc.patient));
	},
});
