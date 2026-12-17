// The day's Bowie-Dick test of a steam sterilizer is a cycle with the Bowie-Dick program.
frappe.ui.form.on("Sterilizer", {
	refresh(frm) {
		if (frm.is_new()) return;
		const today = frappe.datetime.get_today();
		if (frm.doc.sterilization_method === "Steam Autoclave" && frm.doc.last_bowie_dick !== today) {
			frm.dashboard.set_headline_alert(__("No passed Bowie-Dick test today"), "orange");
		}
		frm.add_custom_button(__("Bowie-Dick Test"), () => frappe.new_doc("Sterilization Cycle", { sterilizer: frm.doc.name, program: "Bowie-Dick Test" }));
		frm.add_custom_button(__("New Cycle"), () => frappe.new_doc("Sterilization Cycle", { sterilizer: frm.doc.name })).addClass("btn-primary");
	},
});
