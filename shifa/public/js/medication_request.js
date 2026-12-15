// A submitted, active medication request had only a "Status" menu, so the pharmacist could not
// tell how to approve it. "Dispense" makes the invoice for what is left: submitting that invoice
// takes the medicine off the pharmacy shelf and marks the request completed.
frappe.ui.form.on("Medication Request", {
	refresh(frm) {
		add_dispense_button(frm);
	},
});

function add_dispense_button(frm) {
	const doc = frm.doc;
	if (doc.docstatus !== 1 || doc.status !== "active-Medication Request Status") return;
	if (doc.billing_status === "Invoiced") return;
	if (!frappe.model.can_create("Sales Invoice")) return;
	frm.add_custom_button(__("Dispense Medicine"), () => {
		frappe
			.call({
				method: "shifa.pharmacy.dispense.make_dispense_invoice",
				args: { medication_request: doc.name },
				freeze: true,
				freeze_message: __("Preparing the invoice..."),
			})
			.then(({ message }) => {
				if (message?.invoice) frappe.set_route("Form", "Sales Invoice", message.invoice);
			});
	}).addClass("btn-primary");
}
