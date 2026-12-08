// "Add Staff Member" on the users list: a short form for a staff login, with a printable slip.
frappe.listview_settings["User"] = frappe.listview_settings["User"] || {};
(function (settings) {
	const parent_onload = settings.onload;
	settings.onload = function (listview) {
		if (parent_onload) parent_onload.apply(this, arguments);
		if (!frappe.user.has_role("System Manager")) return;
		listview.page.add_inner_button(__("Add Staff Member"), () => shifa_add_staff());
	};
})(frappe.listview_settings["User"]);

function shifa_add_staff() {
	const d = new frappe.ui.Dialog({
		title: __("Add Staff Member"),
		fields: [
			{ fieldname: "full_name", fieldtype: "Data", label: __("Full Name"), reqd: 1 },
			{
				fieldname: "username",
				fieldtype: "Data",
				label: __("Username"),
				reqd: 1,
				description: __("English letters or numbers, for example ali.hassan"),
			},
			{
				fieldname: "role_profile",
				fieldtype: "Link",
				options: "Role Profile",
				label: __("Job"),
				reqd: 1,
				// only the hospital's jobs, not ERPNext's (Manufacturing, Purchase...)
				get_query: () => ({ query: "shifa.setup.staff.job_query" }),
			},
			{ fieldname: "mobile", fieldtype: "Data", options: "Phone", label: __("Mobile") },
			{
				fieldname: "practitioner",
				fieldtype: "Link",
				options: "Healthcare Practitioner",
				label: __("Doctor Record"),
				depends_on: "eval:['طبيب','طبيب أشعة'].includes(doc.role_profile)",
				description: __("Link the login to the doctor so their appointments and patients open for them"),
			},
		],
		primary_action_label: __("Create"),
		primary_action(values) {
			frappe
				.call({ method: "shifa.setup.staff.create_staff_user", args: values, freeze: true })
				.then((r) => {
					d.hide();
					shifa_staff_slip(values.full_name, values.role_profile, r.message);
					cur_list && cur_list.refresh();
				});
		},
	});
	d.show();
}
