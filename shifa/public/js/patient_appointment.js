const DEFAULT_APPOINTMENT_TYPE = "كشف جديد";

// Reception marks the patient as arrived; the doctor's "waiting" list and queue number come
// from this. Healthcare only offers "Check In" when the appointment type is walk-in based.
frappe.ui.form.on("Patient Appointment", {
	// A new booking starts on today with the usual visit type, which reception changes when needed.
	onload(frm) {
		if (!frm.is_new()) return;
		if (!frm.doc.appointment_date) frm.set_value("appointment_date", frappe.datetime.get_today());
		if (!frm.doc.appointment_type) {
			frappe.db.get_value("Appointment Type", DEFAULT_APPOINTMENT_TYPE, "name").then(({ message }) => {
				if (message?.name && !frm.doc.appointment_type) frm.set_value("appointment_type", message.name);
			});
		}
	},
	refresh(frm) {
		add_fee_button(frm);
		if (!can_mark_arrived(frm.doc) || !frm.perm[0]?.write) return;
		frm.add_custom_button(__("Patient Arrived"), () => mark_arrived(frm.doc.name).then(() => frm.reload_doc())).addClass(
			"btn-primary"
		);
	},
});

function can_mark_arrived(doc) {
	return (
		!doc.__islocal &&
		["Scheduled", "Open", "Confirmed"].includes(doc.status) &&
		doc.appointment_date === frappe.datetime.get_today()
	);
}

function mark_arrived(name) {
	return frappe
		.call({
			method: "healthcare.healthcare.doctype.patient_appointment.patient_appointment.check_in_appointment",
			args: { appointment_id: name },
			freeze: true,
		})
		.then(() => frappe.show_alert({ message: __("Patient marked as arrived"), indicator: "green" }));
}

// The cashier bills the consultation fee from the appointment in one step.
function add_fee_button(frm) {
	if (frm.is_new() || frm.doc.invoiced || frm.doc.status === "Cancelled") return;
	if (!frappe.model.can_create("Sales Invoice")) return;
	frm.add_custom_button(__("Bill Consultation Fee"), () =>
		frappe
			.call({ method: "shifa.accounts.fees.make_fee_invoice", args: { appointment: frm.doc.name }, freeze: true })
			.then(({ message }) => frappe.set_route("Form", "Sales Invoice", message))
	);
}
