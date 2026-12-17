// The queue sends every five minutes; "Send Now" sends this one at once, "Cancel Message" stops it.
frappe.ui.form.on("WhatsApp Message", {
	refresh(frm) {
		if (frm.is_new() || !["Waiting to Send", "Failed"].includes(frm.doc.status)) return;
		frm.add_custom_button(__("Send Now"), () =>
			frappe.call({ method: "shifa.connect.whatsapp.send_now", args: { name: frm.doc.name } }).then(() => frm.reload_doc())
		).addClass("btn-primary");
		frm.add_custom_button(__("Cancel Message"), () =>
			frappe.call({ method: "shifa.connect.whatsapp.cancel", args: { name: frm.doc.name } }).then(() => frm.reload_doc())
		);
	},
});
