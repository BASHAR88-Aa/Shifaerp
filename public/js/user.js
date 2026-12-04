// "New Password" on a staff user: for when a staff member forgets theirs.
frappe.ui.form.on("User", {
	refresh(frm) {
		if (frm.is_new() || !frappe.user.has_role("System Manager")) return;
		if (["Administrator", "Guest"].includes(frm.doc.name) || frm.doc.user_type !== "System User") return;
		frm.add_custom_button(__("Give New Password"), () => {
			frappe.confirm(__("Make a new password for {0}? Their old password stops working.", [frm.doc.full_name]), () =>
				frappe
					.call({ method: "shifa.setup.staff.reset_staff_password", args: { user: frm.doc.name }, freeze: true })
					.then((r) => shifa_staff_slip(frm.doc.full_name, frm.doc.role_profile_name || "", r.message))
			);
		});
	},
});
