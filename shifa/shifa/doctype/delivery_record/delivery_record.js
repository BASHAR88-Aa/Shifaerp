// A delivery and its newborns. After submitting, each live-born baby has a patient file; the
// "Register Newborns" button opens the files still missing.
frappe.ui.form.on("Delivery Record", {
	setup(frm) {
		frm.set_query("pregnancy", () => ({ filters: { status: "Ongoing" } }));
		frm.set_query("inpatient_record", () => ({ filters: { patient: frm.doc.patient } }));
	},
	refresh(frm) {
		if (frm.doc.pph) frm.dashboard.set_headline_alert(__("Postpartum Haemorrhage"), "red");
		if (frm.doc.docstatus !== 1) return;
		const missing = (frm.doc.newborns || []).some((b) => b.outcome === "Live Birth" && !b.baby_patient);
		if (missing) {
			frm.add_custom_button(__("Register Newborns as Patients"), () =>
				frappe
					.call("shifa.specialty.obstetrics.register_newborns", { delivery: frm.doc.name })
					.then(() => frm.reload_doc())
			).addClass("btn-primary");
		}
		frm.add_custom_button(__("Pregnancy"), () => frappe.set_route("Form", "Pregnancy", frm.doc.pregnancy));
	},
});
