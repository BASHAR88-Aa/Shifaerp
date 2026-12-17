frappe.ui.form.on("Patient", {
	validate(frm) {
		// Lab normal ranges and children's doses depend on the age.
		if (frm.is_new() && !frm.doc.dob) {
			frappe.throw(__("Enter the birth date or the age of the patient"));
		}
	},
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Print Wristband"), () => shifa.print_wristband(frm.doc.name)).addClass("btn-primary");
		frm.add_custom_button(__("Today's Visit"), () => frappe.set_route("patient-visit", frm.doc.name));
		shifa.add_document_buttons(frm, { patient: frm.doc.name });
		if (frappe.model.can_create("Payment Entry")) {
			// a deposit without an admission: the patient's next invoices use it
			frm.add_custom_button(
				__("Collect Deposit"),
				() => shifa.collect_deposit("shifa.inpatient.deposit.collect_patient_deposit", { patient: frm.doc.name }),
				__("Billing")
			);
			// what is left of a deposit after the final bill
			frm.add_custom_button(
				__("Refund to Patient"),
				() =>
					shifa.collect_deposit(
						"shifa.accounts.payments.refund_payment",
						{ patient: frm.doc.name, company: frappe.defaults.get_user_default("Company") },
						null,
						__("Refund to Patient")
					),
				__("Billing")
			);
		}
		if (!frappe.model.can_write("Patient")) return;
		const label = frm.doc.user_id ? __("Reset Portal Password") : __("Give Portal Access");
		frm.add_custom_button(label, () => shifa_portal_access(frm), __("Actions"));
	},
});

function shifa_portal_access(frm) {
	frappe
		.call({ method: "shifa.portal.create_portal_access", args: { patient: frm.doc.name }, freeze: true })
		.then((r) => {
			frm.reload_doc();
			const { login, password } = r.message;
			const url = `${window.location.origin}/my-health`;
			const esc = frappe.utils.escape_html;
			const slip = `
				<div dir="rtl" style="font-size:15px; line-height:2">
					<div><b>${esc(frm.doc.patient_name)}</b></div>
					<div>${__("Website")}: <span dir="ltr">${esc(url)}</span></div>
					<div>${__("Login")}: <b dir="ltr">${esc(login)}</b></div>
					<div>${__("Password")}: <b dir="ltr" style="font-family:monospace">${esc(password)}</b></div>
				</div>`;
			const d = new frappe.ui.Dialog({
				title: __("Patient Portal Login"),
				fields: [
					{ fieldtype: "HTML", options: slip },
					{ fieldtype: "HTML", options: `<p class="text-muted small">${__("Give this to the patient now. The password is not shown again.")}</p>` },
				],
				primary_action_label: __("Print"),
				primary_action() {
					const w = window.open("", "_blank");
					w.document.write(`<html dir="rtl"><body onload="window.print()">${slip}</body></html>`);
					w.document.close();
				},
			});
			d.show();
		});
}
