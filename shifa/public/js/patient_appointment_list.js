// Healthcare opens the appointments list filtered to status "Open", but a booked appointment is
// "Scheduled", so the list looked empty. Open it on the appointments still to come instead.
// Each of today's appointments gets an "Arrived" button for reception.
frappe.listview_settings["Patient Appointment"] = frappe.listview_settings["Patient Appointment"] || {};
Object.assign(frappe.listview_settings["Patient Appointment"], {
	filters: [
		["appointment_date", ">=", frappe.datetime.get_today()],
		["status", "not in", ["Cancelled", "Closed", "No Show", "Checked Out"]],
	],
	add_fields: ["status", "appointment_date"],
	button: {
		show(doc) {
			return (
				["Scheduled", "Open", "Confirmed"].includes(doc.status) &&
				doc.appointment_date === frappe.datetime.get_today() &&
				frappe.model.can_write("Patient Appointment")
			);
		},
		get_label() {
			return __("Arrived");
		},
		get_description(doc) {
			return __("Mark {0} as arrived", [doc.patient_name || doc.name]);
		},
		action(doc) {
			frappe
				.call({
					method: "healthcare.healthcare.doctype.patient_appointment.patient_appointment.check_in_appointment",
					args: { appointment_id: doc.name },
					freeze: true,
				})
				.then(() => {
					frappe.show_alert({ message: __("Patient marked as arrived"), indicator: "green" });
					cur_list.refresh();
				});
		},
	},
});
