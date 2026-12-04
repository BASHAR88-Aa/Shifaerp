frappe.ui.form.on("Shifa Settings", {
	refresh(frm) {
		if (frm.doc.rate_date) {
			frm.set_intro(__("Last exchange rate update: {0}", [frappe.datetime.str_to_user(frm.doc.rate_date)]));
		}
	},
});
