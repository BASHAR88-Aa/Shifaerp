// Deposit and statement buttons on the admission form.
frappe.ui.form.on("Inpatient Record", {
	refresh(frm) {
		shifa.show_clearance(frm, ["Admitted", "Discharge Scheduled"]);
		if (frm.is_new()) return;
		if (frm.doc.patient && !["Discharged", "Cancelled"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Print Wristband"), () => shifa.print_wristband(frm.doc.patient));
		}
		shifa.add_document_buttons(frm, {
			patient: frm.doc.patient,
			inpatient_record: frm.doc.name,
			practitioner: frm.doc.primary_practitioner,
		});
		frm.add_custom_button(
			__("Inpatient Statement"),
			() => frappe.set_route("query-report", "Inpatient Statement", { inpatient_record: frm.doc.name }),
			__("Billing")
		);
		if (!["Discharged", "Cancelled"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Collect Deposit"), () => collect_deposit(frm), __("Billing"));
			frm.add_custom_button(__("Surgery Package"), () => open_package(frm), __("Billing"));
		}
	},
});

function collect_deposit(frm) {
	const dialog = new frappe.ui.Dialog({
		title: __("Collect Deposit"),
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
			{ fieldname: "amount", fieldtype: "Float", label: __("Amount (in the cash box currency)"), reqd: 1 },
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

// The admission's package if it has one; otherwise the patient's quoted one, linked to this
// admission, or a new one.
function open_package(frm) {
	frappe.db
		.get_list("Patient Package", {
			filters: { patient: frm.doc.patient, status: ["in", ["Quoted", "Active"]] },
			fields: ["name", "inpatient_record"],
			order_by: "creation desc",
		})
		.then((rows) => {
			const mine = rows.find((r) => r.inpatient_record === frm.doc.name);
			const quoted = rows.find((r) => !r.inpatient_record);
			if (mine) return frappe.set_route("Form", "Patient Package", mine.name);
			if (quoted) {
				return frappe.db
					.set_value("Patient Package", quoted.name, "inpatient_record", frm.doc.name)
					.then(() => frappe.set_route("Form", "Patient Package", quoted.name));
			}
			frappe.new_doc("Patient Package", { patient: frm.doc.patient, inpatient_record: frm.doc.name, company: frm.doc.company });
		});
}
