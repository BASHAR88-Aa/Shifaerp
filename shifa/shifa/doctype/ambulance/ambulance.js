frappe.ui.form.on("Ambulance", {
	refresh(frm) {
		const colors = { Available: "green", "On Mission": "blue", Maintenance: "orange", "Out of Service": "red" };
		if (colors[frm.doc.status]) frm.dashboard.set_headline_alert(__(frm.doc.status), colors[frm.doc.status]);
		if (frm.is_new()) return;
		if (frm.doc.status === "Available") {
			frm.add_custom_button(__("New Trip"), () => frappe.new_doc("Ambulance Trip", { ambulance: frm.doc.name })).addClass("btn-primary");
			frm.add_custom_button(__("Maintenance"), () => frm.call("set_status", { status: "Maintenance" }).then(() => frm.reload_doc()), __("Status"));
		} else if (frm.doc.status !== "On Mission") {
			frm.add_custom_button(__("Available"), () => frm.call("set_status", { status: "Available" }).then(() => frm.reload_doc()), __("Status"));
		}
		frm.add_custom_button(__("Ambulance Board"), () => frappe.set_route("query-report", "Ambulance Board"));
	},
});
