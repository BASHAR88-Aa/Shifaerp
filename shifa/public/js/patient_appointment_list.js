// Healthcare opens the appointments list filtered to status "Open", but a booked appointment is
// "Scheduled", so the list looked empty. Open it on the appointments still to come instead.
frappe.listview_settings["Patient Appointment"] = frappe.listview_settings["Patient Appointment"] || {};
Object.assign(frappe.listview_settings["Patient Appointment"], {
	filters: [
		["appointment_date", ">=", frappe.datetime.get_today()],
		["status", "not in", ["Cancelled", "Closed", "No Show", "Checked Out"]],
	],
});
