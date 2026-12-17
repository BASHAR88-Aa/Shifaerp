// A pending checkout can be checked with the provider; an open link can be cancelled.
frappe.ui.form.on("Online Payment Transaction", {
	refresh(frm) {
		if (frm.is_new()) return;
		if (frm.doc.status === "Pending" && frm.doc.provider) {
			frm.add_custom_button(__("Check Payment Status"), () =>
				frappe.call({ method: "shifa.connect.payments.check_status", args: { name: frm.doc.name }, freeze: true }).then(() => frm.reload_doc())
			).addClass("btn-primary");
		}
		if (["Link Created", "Pending", "Failed", "Expired"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Cancel Link"), () =>
				frappe.call({ method: "shifa.connect.payments.cancel_link", args: { name: frm.doc.name } }).then(() => frm.reload_doc())
			);
		}
	},
});
