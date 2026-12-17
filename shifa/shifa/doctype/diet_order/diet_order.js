frappe.ui.form.on("Diet Order", {
	setup(frm) {
		frm.set_query("inpatient_record", () => ({ filters: { status: ["in", ["Admitted", "Discharge Scheduled", "Admission Scheduled"]] } }));
		frm.set_query("diet_type", () => ({ filters: { disabled: 0 } }));
	},
	refresh(frm) {
		if (frm.doc.order_status === "Replaced") frm.dashboard.set_headline_alert(__("Replaced by a later diet order"), "orange");
		if (!frm.is_new() && frm.doc.inpatient_record) {
			frm.add_custom_button(__("Diet History"), () => frappe.set_route("List", "Diet Order", { inpatient_record: frm.doc.inpatient_record }));
		}
	},
});
