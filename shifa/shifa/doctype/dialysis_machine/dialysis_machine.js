frappe.ui.form.on("Dialysis Machine", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Disinfected Now"), () => {
			frm.set_value("last_disinfection", frappe.datetime.now_datetime());
			frm.save();
		});
	},
});
