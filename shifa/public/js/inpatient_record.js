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
			frm.add_custom_button(
				__("Collect Deposit"),
				() => shifa.collect_deposit("shifa.inpatient.deposit.collect_deposit", { inpatient_record: frm.doc.name }),
				__("Billing")
			);
			frm.add_custom_button(__("Surgery Package"), () => open_package(frm), __("Billing"));
		}
		add_icu_buttons(frm);
	},
});

// The hourly flowsheet and the daily SOFA score of an ICU patient.
function add_icu_buttons(frm) {
	if (!["Admitted", "Discharge Scheduled"].includes(frm.doc.status) || !frappe.model.can_read("ICU Flowsheet")) return;
	const group = __("Intensive Care");
	const values = { inpatient_record: frm.doc.name };
	if (frappe.model.can_create("ICU Flowsheet")) {
		frm.add_custom_button(__("New Flowsheet Reading"), () => frappe.new_doc("ICU Flowsheet", values), group);
	}
	frm.add_custom_button(__("ICU Flowsheet"), () => frappe.set_route("List", "ICU Flowsheet", values), group);
	if (frappe.model.can_create("SOFA Score")) {
		frm.add_custom_button(__("SOFA Score"), () => frappe.new_doc("SOFA Score", values), group);
	}
	frm.add_custom_button(__("ICU Board"), () => frappe.set_route("query-report", "ICU Board"), group);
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
