// Deposit and statement buttons on the admission form.
frappe.ui.form.on("Inpatient Record", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(
			__("Inpatient Statement"),
			() => frappe.set_route("query-report", "Inpatient Statement", { inpatient_record: frm.doc.name }),
			__("Billing")
		);
		if (!["Discharged", "Cancelled"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Collect Deposit"), () => collect_deposit(frm), __("Billing"));
		}
	},
});

function collect_deposit(frm) {
	const dialog = new frappe.ui.Dialog({
		title: __("Collect Deposit"),
		fields: [
			{ fieldname: "amount", fieldtype: "Currency", label: __("Amount"), reqd: 1 },
			{
				fieldname: "mode_of_payment",
				fieldtype: "Link",
				options: "Mode of Payment",
				label: __("Mode of Payment"),
				default: "Cash",
				reqd: 1,
			},
			{ fieldname: "reference_no", fieldtype: "Data", label: __("Receipt No.") },
		],
		primary_action_label: __("Collect"),
		primary_action(values) {
			frappe
				.call("shifa.inpatient.deposit.collect_deposit", { inpatient_record: frm.doc.name, ...values })
				.then((r) => {
					dialog.hide();
					frappe.show_alert({ message: __("Deposit {0} recorded", [r.message]), indicator: "green" });
				});
		},
	});
	dialog.show();
}
