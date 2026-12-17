frappe.ui.form.on("Dhamani Eligibility Check", {
	refresh(frm) {
		if (frm.is_new() || !frm.has_perm("write")) return;
		frm.add_custom_button(__("Check with Dhamani"), () =>
			frappe
				.call({ method: "shifa.connect.dhamani.check_with_api", args: { name: frm.doc.name }, freeze: true })
				.then(() => frm.reload_doc())
		);
	},
});
