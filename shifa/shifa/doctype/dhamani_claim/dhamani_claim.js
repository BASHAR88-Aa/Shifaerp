frappe.ui.form.on("Dhamani Claim", {
	setup(frm) {
		frm.set_query("payer_contract", () => ({ filters: { is_dhamani: 1 } }));
	},
	refresh(frm) {
		if (frm.is_new() || !frm.has_perm("write")) return;
		const run = (method) => frm.call({ method, doc: frm.doc, freeze: true }).then(() => frm.reload_doc());
		frm.add_custom_button(__("Get Invoices"), () => run("get_invoices"));
		frm.add_custom_button(__("Read Invoices Again"), () => run("refresh_invoices"));
		frm.add_custom_button(__("Make Claim File"), () => run("make_claim_file"), __("Dhamani"));
		frm.add_custom_button(__("Send to Dhamani"), () => run("send_to_dhamani"), __("Dhamani"));
		if (frm.doc.dhamani_reference) {
			frm.add_custom_button(__("Fetch Claim Status"), () => run("fetch_status"), __("Dhamani"));
		}
		if (frm.doc.problems) {
			frm.dashboard.set_headline_alert(__("Fix the problems listed under Before Sending, then make the claim file."), "orange");
		}
	},
});
