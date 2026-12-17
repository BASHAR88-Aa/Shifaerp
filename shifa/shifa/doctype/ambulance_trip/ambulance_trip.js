// The trip moves on with one button per step; each step stamps its time. Arrival at this hospital
// opens the emergency record.
frappe.ui.form.on("Ambulance Trip", {
	setup(frm) {
		frm.set_query("ambulance", () => ({ filters: { status: "Available", disabled: 0 } }));
		frm.set_query("inpatient_record", () => ({ filters: frm.doc.patient ? { patient: frm.doc.patient } : {} }));
	},
	refresh(frm) {
		if (frm.doc.priority === "Critical" && !["Completed", "Cancelled"].includes(frm.doc.status)) frm.dashboard.set_headline_alert(__("Critical"), "red");
		if (frm.doc.map_link) frm.add_custom_button(__("Open in Maps"), () => window.open(frm.doc.map_link, "_blank"));
		if (frm.is_new()) return;
		const run = (method, args) => (frm.is_dirty() ? frm.save() : Promise.resolve()).then(() => frm.call(method, args)).then(() => frm.reload_doc());
		const steps = { "Call Received": ["Dispatch", "dispatch"], Dispatched: ["On Scene", "on_scene"], "On Scene": ["Transporting", "transport"], Transporting: ["Arrived", "arrive"] };
		const step = steps[frm.doc.status];
		if (step) frm.add_custom_button(__(step[0]), () => run(step[1])).addClass("btn-primary");
		if (["Arrived", "On Scene"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Complete Trip"), () =>
				frappe.prompt(
					{ fieldname: "odometer_end", fieldtype: "Int", label: __("Odometer End"), default: frm.doc.odometer_end || frm.doc.odometer_start },
					({ odometer_end }) => run("complete", { odometer_end }),
					__("Complete Trip")
				)
			).addClass(frm.doc.status === "Arrived" ? "btn-primary" : "");
		}
		if (["Call Received", "Dispatched", "On Scene"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Cancel Trip"), () =>
				frappe.prompt({ fieldname: "reason", fieldtype: "Data", label: __("Cancel Reason"), reqd: 1 }, ({ reason }) => run("cancel_trip", { reason }), __("Cancel Trip"))
			);
		}
		if (frm.doc.emergency_record) frm.add_custom_button(__("Emergency Record"), () => frappe.set_route("Form", "Emergency Record", frm.doc.emergency_record));
		frm.add_custom_button(__("Ambulance Board"), () => frappe.set_route("query-report", "Ambulance Board"));
	},
	trip_type(frm) {
		const destination = { "Transfer to Another Facility": "Other Facility", "Event Standby": "No Transport", "Discharge Home": "Home" };
		frm.set_value("destination_type", destination[frm.doc.trip_type] || "This Hospital");
	},
	ambulance(frm) {
		if (!frm.doc.ambulance) return;
		frappe.db.get_value("Ambulance", frm.doc.ambulance, ["driver", "odometer"]).then(({ message }) => {
			if (!message) return;
			if (!frm.doc.driver) frm.set_value("driver", message.driver);
			if (!frm.doc.odometer_start) frm.set_value("odometer_start", message.odometer);
		});
	},
	inpatient_record(frm) {
		if (!frm.doc.inpatient_record) return;
		frappe.db.get_value("Inpatient Record", frm.doc.inpatient_record, "patient").then(({ message }) => message && frm.set_value("patient", message.patient));
	},
});
