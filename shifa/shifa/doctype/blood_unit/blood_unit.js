// Transfusion of an issued unit (with any reaction), return to stock, discard.
frappe.ui.form.on("Blood Unit", {
	refresh(frm) {
		if (frm.doc.status === "Available" && frm.doc.days_to_expiry <= 3) {
			frm.dashboard.set_headline_alert(__("Expires in {0} days", [frm.doc.days_to_expiry]), "orange");
		}
		if (frm.is_new()) return;
		const run = (method, args) => frm.call(method, args).then(() => frm.reload_doc());
		if (frm.doc.status === "Issued Out") {
			frm.add_custom_button(__("Transfusion Completed"), () => {
				const d = new frappe.ui.Dialog({
					title: __("Transfusion Completed"),
					fields: [
						{ fieldname: "reaction", fieldtype: "Select", label: __("Transfusion Reaction"), options: ["No Reaction", "Febrile", "Allergic", "Haemolytic", "TRALI / Respiratory", "Other"], default: "No Reaction", reqd: 1 },
						{ fieldname: "reaction_notes", fieldtype: "Small Text", label: __("Reaction Notes") },
					],
					primary_action_label: __("Save"),
					primary_action(values) {
						d.hide();
						run("mark_transfused", values);
					},
				});
				d.show();
			}).addClass("btn-primary");
		}
		if (["Reserved", "Issued Out"].includes(frm.doc.status) && !frm.doc.invoiced) {
			frm.add_custom_button(__("Return to Stock"), () => run("return_to_stock"));
		}
		if (["Quarantine", "Available", "Reserved"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Discard Unit"), () =>
				frappe.prompt({ fieldname: "reason", fieldtype: "Data", label: __("Discard Reason"), reqd: 1 }, ({ reason }) => run("discard", { reason }), __("Discard Unit"))
			);
		}
		if (frm.doc.blood_request) frm.add_custom_button(__("Blood Request"), () => frappe.set_route("Form", "Blood Request", frm.doc.blood_request));
	},
});
