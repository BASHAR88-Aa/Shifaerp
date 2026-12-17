const DEFAULT_APPOINTMENT_TYPE = "كشف جديد";

// Reception marks the patient as arrived; the doctor's "waiting" list and queue number come
// from this. Healthcare only offers "Check In" when the appointment type is walk-in based.
// The button used to show only on the booked day, so a patient who came on another day could
// not be checked in at all.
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
	// The department comes from the doctor, so reception does not have to know it.
	practitioner(frm) {
		if (!frm.doc.practitioner) return;
		practitioner_department(frm.doc.practitioner).then((department) => {
			if (department && frm.doc.department !== department) frm.set_value("department", department);
		});
	},
	refresh(frm) {
		use_standard_save_button(frm);
		add_fee_button(frm);
		if (!frm.is_new() && frm.doc.patient) {
			frm.add_custom_button(__("Patient Visit"), () => {
				frappe.route_options = { patient: frm.doc.patient };
				frappe.set_route("patient-visit", frm.doc.patient);
			});
		}
		add_video_call_buttons(frm);
		if (!can_mark_arrived(frm.doc) || !frm.perm[0]?.write) return;
		frm.add_custom_button(__("Patient Arrived"), () => mark_arrived(frm.doc).then(() => frm.reload_doc())).addClass(
			"btn-primary"
		);
	},
});

// Healthcare replaces the Save button of a saved appointment with `() => frm.save()`. The page
// keeps the button spinning ("Saving...") until that promise settles, and it never does when
// there is nothing to save or a required field is empty, so the button stayed stuck. Frappe's
// own Save hands the button to the save, which frees it on every path.
function use_standard_save_button(frm) {
	if (frm.is_new() || frm.doc.docstatus !== 0 || !frm.perm[0]?.write) return;
	frm.page.btn_primary.removeAttr("aria-busy");
	frm.page.set_primary_action(__("Save"), function () {
		return frm.save("Save", null, this);
	});
}

// Any booking still waiting for the patient can be marked arrived, whatever its date: a patient
// who comes on another day than the one booked is moved to today (shifa.reception.arrival).
const ARRIVING = ["Scheduled", "Open", "Confirmed", "No Show"];

function can_mark_arrived(doc) {
	return !doc.__islocal && ARRIVING.includes(doc.status);
}

function mark_arrived(doc) {
	const go = () =>
		frappe
			.call({ method: "shifa.reception.arrival.mark_arrived", args: { appointment: doc.name }, freeze: true })
			.then(({ message }) => {
				const moved = message?.moved_from;
				frappe.show_alert({
					message: moved
						? __("Patient marked as arrived, appointment moved to today")
						: __("Patient marked as arrived"),
					indicator: "green",
				});
				return message;
			});
	if (doc.appointment_date === frappe.datetime.get_today()) return go();
	return new Promise((resolve) =>
		frappe.confirm(
			__("This appointment is booked for {0}. Mark the patient as arrived and move the appointment to today?", [
				frappe.datetime.str_to_user(doc.appointment_date),
			]),
			() => go().then(resolve)
		)
	);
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

function practitioner_department(practitioner) {
	return frappe.db
		.get_value("Healthcare Practitioner", practitioner, "department")
		.then(({ message }) => message?.department);
}

// Healthcare's "Available slots" window wants the department first, then filters the doctors by
// it. There the department fills in from the chosen doctor too, so picking the doctor is enough.
(() => {
	if (frappe.ui.Dialog.prototype.shifa_slots_patched) return;
	frappe.ui.Dialog.prototype.shifa_slots_patched = true;
	const show = frappe.ui.Dialog.prototype.show;
	frappe.ui.Dialog.prototype.show = function (...args) {
		if (this.title === __("Available slots") && this.fields_dict?.practitioner && this.fields_dict?.department) {
			fill_department_from_practitioner(this);
		}
		return show.apply(this, args);
	};
})();

function fill_department_from_practitioner(d) {
	if (d.shifa_department_filled) return;
	d.shifa_department_filled = true;
	d.fields_dict.department.df.reqd = 0;
	d.fields_dict.department.refresh();
	const practitioner_field = d.fields_dict.practitioner;
	const on_change = practitioner_field.df.onchange;
	practitioner_field.df.onchange = function (...args) {
		const practitioner = d.get_value("practitioner");
		const result = on_change ? on_change.apply(this, args) : undefined;
		if (practitioner && !d.get_value("department")) {
			practitioner_department(practitioner).then((department) => {
				// set the field directly: the department's own handler would clear the doctor
				if (department) d.fields_dict.department.set_input(department);
			});
		}
		return result;
	};
}

// A video visit: the doctor opens the private room, which records when the call started, and
// ends it afterwards.
function add_video_call_buttons(frm) {
	const doc = frm.doc;
	if (frm.is_new() || !doc.shifa_video_visit || !frm.perm[0]?.write) return;
	if (["Cancelled", "Closed", "No Show"].includes(doc.status)) return;
	frm.add_custom_button(__("Start Video Call"), () => {
		// open the tab inside the click, before the call, so the browser does not block it
		const tab = window.open("", "_blank");
		frappe.call({ method: "shifa.connect.telemedicine.start_video_call", args: { appointment: doc.name } }).then(({ message }) => {
			if (tab && message) tab.location = message;
			frm.reload_doc();
		});
	}).addClass(doc.shifa_call_started ? "" : "btn-primary");
	if (doc.shifa_call_started && !doc.shifa_call_ended) {
		frm.add_custom_button(__("End Video Call"), () =>
			frappe.call({ method: "shifa.connect.telemedicine.end_video_call", args: { appointment: doc.name } }).then(() => frm.reload_doc())
		);
	}
}
