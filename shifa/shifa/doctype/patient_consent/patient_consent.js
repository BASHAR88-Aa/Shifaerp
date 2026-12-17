// Signing is submitting: the text and signatures are frozen. A refusal or a later revocation is
// kept on file with its reason.
frappe.ui.form.on("Patient Consent", {
	refresh(frm) {
		if (frm.is_new()) return;
		if (frm.doc.docstatus === 0 && frm.perm[0]?.submit) {
			frm.page.set_primary_action(__("Sign"), () => frm.savesubmit());
			frm.add_custom_button(__("Patient Refused"), () => ask_reason(frm, "refuse", __("Reason of the refusal")));
		}
		if (frm.doc.docstatus === 1 && frm.doc.status === "Signed" && frm.perm[0]?.submit) {
			frm.add_custom_button(__("Revoke Consent"), () => ask_reason(frm, "revoke", __("Reason of the revocation")));
		}
		const colors = { "To Sign": "orange", Signed: "green", Refused: "red", Revoked: "red" };
		frm.page.set_indicator(__(frm.doc.status), colors[frm.doc.status] || "gray");
	},
});

function ask_reason(frm, action, label) {
	frappe.prompt({ fieldname: "reason", fieldtype: "Small Text", label, reqd: 1 }, ({ reason }) => {
		frappe
			.call({
				method: `shifa.shifa.doctype.patient_consent.patient_consent.${action}`,
				args: { name: frm.doc.name, reason },
				freeze: true,
			})
			.then(() => frm.reload_doc());
	});
}
