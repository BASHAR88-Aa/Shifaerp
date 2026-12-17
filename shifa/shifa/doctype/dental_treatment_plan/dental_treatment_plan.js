// Dental treatment plan: select procedures in the table, then "Mark Done" on this visit, "Cancel" or
// "Back to Planned". Print the Arabic estimate for the patient.
frappe.ui.form.on("Dental Treatment Plan", {
	setup(frm) {
		frm.set_query("procedure", "items", () => ({ filters: { disabled: 0 } }));
	},
	refresh(frm) {
		if (frm.is_new()) return;
		const selected = () => frm.fields_dict.items.grid.get_selected_children().map((r) => r.name);
		const act = (method, args) => {
			const rows = selected();
			if (!rows.length) return frappe.msgprint(__("Please select the procedures."));
			frm.call(method, { rows, ...(args || {}) }).then(() => frm.reload_doc());
		};
		if (frm.doc.status === "Proposed") frm.add_custom_button(__("Patient Accepted"), () => frm.call("accept").then(() => frm.reload_doc()));
		if (frm.doc.status !== "Cancelled" && frm.doc.status !== "Completed") {
			frm.add_custom_button(__("Mark Done"), () => {
				if (!selected().length) return frappe.msgprint(__("Please select the procedures."));
				frappe.prompt(
					{ fieldname: "encounter", fieldtype: "Link", options: "Patient Encounter", label: __("Patient Encounter"), default: frm.doc.encounter,
						get_query: () => ({ filters: { patient: frm.doc.patient } }) },
					(v) => act("mark_done", v),
					__("Procedures Done")
				);
			}).addClass("btn-primary");
			frm.add_custom_button(__("Cancel Procedures"), () => act("cancel_procedures"), __("Procedures"));
		}
		frm.add_custom_button(__("Back to Planned"), () => act("reset_procedures"), __("Procedures"));
		if (frm.doc.status !== "Cancelled") {
			frm.add_custom_button(__("Cancel Plan"), () => frappe.confirm(__("Cancel the procedures still planned?"), () => frm.call("cancel_plan").then(() => frm.reload_doc())), __("Procedures"));
		}
		frm.add_custom_button(__("Dental Chart"), () =>
			frappe.call("shifa.specialty.dental.open_chart", { patient: frm.doc.patient }).then(({ message }) => frappe.set_route("Form", "Dental Chart", message))
		);
	},
});

frappe.ui.form.on("Dental Treatment Plan Item", {
	rate: (frm, cdt, cdn) => shifa_dental_amount(frm, cdt, cdn),
	discount_percentage: (frm, cdt, cdn) => shifa_dental_amount(frm, cdt, cdn),
	procedure(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.procedure) return;
		frappe.db.get_value("Dental Procedure", row.procedure, "item").then(({ message }) => {
			if (!message.item) return;
			frappe.call("shifa.specialty.dental.procedure_price", { item: message.item }).then(({ message: rate }) => {
				frappe.model.set_value(cdt, cdn, "rate", rate);
			});
		});
	},
});

function shifa_dental_amount(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	frappe.model.set_value(cdt, cdn, "amount", flt(row.rate) * (1 - flt(row.discount_percentage) / 100));
}
