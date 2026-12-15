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
		if (!can_mark_arrived(frm.doc) || !frm.perm[0]?.write) return;
		frm.add_custom_button(__("Patient Arrived"), () => mark_arrived(frm.doc.name).then(() => frm.reload_doc())).addClass(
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
