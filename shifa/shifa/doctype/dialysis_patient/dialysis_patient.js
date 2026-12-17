frappe.ui.form.on("Dialysis Patient", {
	setup(frm) {
		frm.set_query("machine", "schedule", () => ({ filters: { disabled: 0, isolation: frm.doc.isolation || "Negative" } }));
	},
	refresh(frm) {
		if (frm.doc.isolation && frm.doc.isolation !== "Negative") frm.dashboard.set_headline_alert(__(frm.doc.isolation), "red");
		if (frm.is_new()) return;
		frm.add_custom_button(__("Dialysis Sessions"), () => frappe.set_route("List", "Dialysis Session", { patient: frm.doc.patient }));
		frm.add_custom_button(__("New Dialysis Session"), () => frappe.new_doc("Dialysis Session", { patient: frm.doc.patient }));
	},
});
