frappe.ui.form.on("Lab Analyzer Message", {
	refresh(frm) {
		if (frm.is_new() || !frm.has_perm("write")) return;
		frm.add_custom_button(__("Process Again"), () =>
			frm
				.save()
				.then(() =>
					frappe.call({ method: "shifa.connect.lab_interface.reprocess", args: { name: frm.doc.name }, freeze: true })
				)
				.then(() => frm.reload_doc())
		);
		for (const name of (frm.doc.lab_tests || "").split(",").map((s) => s.trim()).filter(Boolean)) {
			if (name.startsWith("HLC-OBS")) continue;
			frm.add_custom_button(name, () => frappe.set_route("Form", "Lab Test", name), __("Open Lab Test"));
		}
	},
});
