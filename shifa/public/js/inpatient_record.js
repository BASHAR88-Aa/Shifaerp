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
		add_inpatient_support_buttons(frm);
		if (frappe.boot.shifa_ai_enabled && frm.doc.status !== "Cancelled") {
			frm.add_custom_button(__("Draft Discharge Summary"), () => ai_discharge_summary(frm), __("AI Assistant"));
		}
	},
});

// The AI assistant drafts the discharge note; the doctor edits and owns it.
function ai_discharge_summary(frm) {
	const go = (replace) =>
		frappe
			.call({
				method: "shifa.connect.ai.discharge_summary",
				args: { inpatient_record: frm.doc.name, replace: replace ? 1 : 0 },
				freeze: true,
				freeze_message: __("Asking the AI assistant..."),
			})
			.then(() => {
				frm.reload_doc();
				frappe.msgprint({
					title: __("Draft Discharge Summary"),
					indicator: "orange",
					message: __("The draft was written into the Discharge Note. AI suggestions must be reviewed by the treating clinician before use."),
				});
			});
	const note = frappe.utils.html2text(frm.doc.discharge_note || "").trim();
	if (note) frappe.confirm(__("Replace the current discharge note with an AI draft?"), () => go(true));
	else go(false);
}

// Blood requests, the diet order and its history, and an ambulance for a transfer or the trip home.
function add_inpatient_support_buttons(frm) {
	if (!["Admitted", "Discharge Scheduled", "Admission Scheduled"].includes(frm.doc.status)) return;
	const group = __("Support Services");
	const record = frm.doc.name;
	if (frappe.model.can_create("Blood Request")) {
		frm.add_custom_button(__("Blood Request"), () =>
			frappe.call("shifa.support.blood_bank.new_request", { inpatient_record: record }).then(({ message }) => frappe.new_doc("Blood Request", message)),
			group
		);
	}
	if (frappe.model.can_read("Blood Request")) {
		frm.add_custom_button(__("Blood Requests"), () => frappe.set_route("List", "Blood Request", { inpatient_record: record }), group);
	}
	if (frappe.model.can_create("Diet Order")) {
		frm.add_custom_button(__("Diet Order"), () =>
			frappe.call("shifa.support.kitchen.new_diet_order", { inpatient_record: record }).then(({ message }) => frappe.new_doc("Diet Order", message)),
			group
		);
	}
	if (frappe.model.can_read("Diet Order")) {
		frm.add_custom_button(__("Diet History"), () => frappe.set_route("List", "Diet Order", { inpatient_record: record }), group);
	}
	if (frappe.model.can_create("Ambulance Trip")) {
		frm.add_custom_button(__("Ambulance Trip"), () =>
			frappe.call("shifa.support.ambulance.new_trip", { inpatient_record: record }).then(({ message }) => frappe.new_doc("Ambulance Trip", message)),
			group
		);
	}
	if (frm.doc.shifa_diet_type) {
		frappe.db.get_value("Diet Type", frm.doc.shifa_diet_type, "is_npo").then(({ message }) => {
			if (message && message.is_npo) frm.dashboard.set_headline_alert(__("Nothing by Mouth (NPO)"), "orange");
		});
	}
}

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
