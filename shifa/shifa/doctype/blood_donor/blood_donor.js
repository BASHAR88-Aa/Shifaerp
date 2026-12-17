// The donor's eligibility in the header, and New Donation for an eligible donor.
frappe.ui.form.on("Blood Donor", {
	refresh(frm) {
		if (frm.is_new()) return;
		if (frm.doc.eligible) {
			frm.dashboard.set_headline_alert(__("Can Donate Now"), "green");
			if (frappe.model.can_create("Blood Donation")) {
				frm.add_custom_button(__("New Donation"), () =>
					frm.call("new_donation").then(({ message }) => frappe.new_doc("Blood Donation", message))
				).addClass("btn-primary");
			}
		} else if (frm.doc.not_eligible_reason) {
			frm.dashboard.set_headline_alert(frm.doc.not_eligible_reason, frm.doc.permanently_deferred ? "red" : "orange");
		}
	},
	patient(frm) {
		if (!frm.doc.patient) return;
		frappe.db.get_value("Patient", frm.doc.patient, ["patient_name", "sex", "dob", "blood_group", "mobile"]).then(({ message: p }) => {
			if (!p) return;
			if (!frm.doc.donor_name) frm.set_value("donor_name", p.patient_name);
			if (!frm.doc.gender && p.sex) frm.set_value("gender", p.sex);
			if (!frm.doc.date_of_birth && p.dob) frm.set_value("date_of_birth", p.dob);
			if (!frm.doc.blood_group && p.blood_group) frm.set_value("blood_group", p.blood_group);
			if (!frm.doc.mobile_no && p.mobile) frm.set_value("mobile_no", p.mobile);
		});
	},
});
