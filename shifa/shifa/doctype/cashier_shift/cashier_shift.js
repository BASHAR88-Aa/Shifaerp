// Opening a shift is saving a new one with the cash in the drawer. Closing asks for the cash counted
// in dinars and in dollars and freezes the totals; the closing report prints in Arabic.
frappe.ui.form.on("Cashier Shift", {
	refresh(frm) {
		const colors = { Open: "green", Closed: "gray" };
		frm.page.set_indicator(__(frm.doc.status), colors[frm.doc.status] || "gray");
		if (frm.is_new()) return;
		frm.add_custom_button(__("Payments"), () =>
			frappe.set_route("List", "Payment Entry", { shifa_cashier_shift: frm.doc.name })
		);
		if (frm.doc.status === "Open" && frm.perm[0]?.write) {
			frm.page.set_primary_action(__("Close Shift"), () => close_shift(frm));
		} else {
			frm.page.set_primary_action(__("Print Closing Report"), () => frm.print_doc());
		}
	},
});

function close_shift(frm) {
	const money = (value, currency) => format_currency(value, currency);
	const d = frm.doc;
	const dialog = new frappe.ui.Dialog({
		title: __("Close Shift"),
		fields: [
			{
				fieldtype: "HTML",
				options: `<p>${__("Count the cash in the drawer. Expected now: {0} and {1}.", [
					money(d.expected_cash_iqd, d.base_currency),
					money(d.expected_cash_usd, d.foreign_currency),
				])}</p>`,
			},
			{ fieldname: "counted_cash_iqd", fieldtype: "Currency", options: d.base_currency, label: __("Counted Cash (IQD)"), reqd: 1 },
			{ fieldname: "counted_cash_usd", fieldtype: "Currency", options: d.foreign_currency, label: __("Counted Cash (USD)"), default: 0 },
			{ fieldname: "notes", fieldtype: "Small Text", label: __("Notes"), default: d.notes },
		],
		primary_action_label: __("Close Shift"),
		primary_action(values) {
			frappe.confirm(__("Close this cashier shift? Its payments are then counted and can no longer be cancelled by the cashier."), () =>
				frm.call({ method: "close_shift", doc: frm.doc, args: values, freeze: true }).then(() => {
					dialog.hide();
					frm.reload_doc();
				})
			);
		},
	});
	dialog.show();
}
