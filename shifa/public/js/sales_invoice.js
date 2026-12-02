// Take payment for an invoice in dinars or dollars.
frappe.ui.form.on("Sales Invoice", {
	refresh(frm) {
		if (frm.doc.docstatus !== 1 || !frm.doc.patient || frm.doc.outstanding_amount <= 0 || frm.doc.is_return) return;
		frm.add_custom_button(__("Receive Payment (IQD / USD)"), () => {
			const dialog = new frappe.ui.Dialog({
				title: __("Receive Payment"),
				fields: [
					{
						fieldname: "mode_of_payment",
						fieldtype: "Link",
						options: "Mode of Payment",
						label: __("Mode of Payment"),
						default: "Cash",
						reqd: 1,
						description: __("Choose the dollar cash box to take dollars; they are converted at today's rate."),
					},
					{
						fieldname: "amount",
						fieldtype: "Float",
						label: __("Amount (in the cash box currency)"),
						default: frm.doc.outstanding_amount,
						reqd: 1,
					},
				],
				primary_action_label: __("Receive"),
				primary_action(values) {
					frappe
						.call("shifa.accounts.payments.receive_payment", {
							patient: frm.doc.patient,
							company: frm.doc.company,
							sales_invoice: frm.doc.name,
							...values,
						})
						.then((r) => {
							dialog.hide();
							frappe.show_alert({ message: __("Payment {0} recorded", [r.message]), indicator: "green" });
							frm.reload_doc();
						});
				},
			});
			dialog.show();
		});
	},
});
