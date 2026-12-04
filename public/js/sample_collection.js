// A barcode label for the sample tube; scanning it in the lab opens the sample's lab test.
frappe.ui.form.on("Sample Collection", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Print Sample Label"), () => shifa.print_sample_label(frm.doc.name)).addClass("btn-primary");
	},
});
