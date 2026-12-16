// Healthcare opens the appointments list filtered to status "Open", but a booked appointment is
// "Scheduled", so the list looked empty. Open it on the appointments still to come instead.
// Each appointment still waiting for the patient gets an "Arrived" button for reception.
frappe.listview_settings["Patient Appointment"] = frappe.listview_settings["Patient Appointment"] || {};
Object.assign(frappe.listview_settings["Patient Appointment"], {
	filters: [
		["appointment_date", ">=", frappe.datetime.get_today()],
		["status", "not in", ["Cancelled", "Closed", "No Show", "Checked Out"]],
	],
	add_fields: ["status", "appointment_date"],
	button: {
		show(doc) {
			return ["Scheduled", "Open", "Confirmed", "No Show"].includes(doc.status) && frappe.model.can_write("Patient Appointment");
		},
		get_label() {
			return __("Arrived");
		},
		get_description(doc) {
			return __("Mark {0} as arrived", [doc.patient_name || doc.name]);
		},
		action(doc) {
			const go = () =>
				frappe
					.call({ method: "shifa.reception.arrival.mark_arrived", args: { appointment: doc.name }, freeze: true })
					.then(() => {
						frappe.show_alert({ message: __("Patient marked as arrived"), indicator: "green" });
						cur_list.refresh();
					});
			if (doc.appointment_date === frappe.datetime.get_today()) return go();
			frappe.confirm(
				__("This appointment is booked for {0}. Mark the patient as arrived and move the appointment to today?", [
					frappe.datetime.str_to_user(doc.appointment_date),
				]),
				go
			);
		},
	},
});
