frappe.ui.form.on("Patient Package", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Print Quote"), () => frm.print_doc());
		if (!frm.doc.invoiced && frm.doc.status !== "Cancelled" && frm.perm[0]?.write) {
			frm.add_custom_button(__("Cancel Package"), () =>
				frappe.confirm(__("Cancel this package? The admission is then billed service by service."), () =>
					frappe.call("shifa.shifa.doctype.patient_package.patient_package.cancel_package", { name: frm.doc.name }).then(() => frm.reload_doc())
				)
			);
		}
	},
	surgery_package(frm) {
		if (!frm.doc.surgery_package) return;
		frappe.db.get_value("Surgery Package", frm.doc.surgery_package, "price").then(({ message }) => {
			if (message) frm.set_value("price", message.price);
		});
	},
});
