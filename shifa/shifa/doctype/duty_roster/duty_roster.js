// A rotation pattern over a period, turned into HRMS Shift Assignments for the staff listed.
frappe.ui.form.on("Duty Roster", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(frm.doc.status === "Generated" ? __("Generate Again") : __("Generate Shift Assignments"), () => {
			const go = () =>
				frm.call({ method: "generate", doc: frm.doc, freeze: true }).then((r) => {
					frappe.show_alert({ message: __("{0} shifts assigned", [r.message]), indicator: "green" });
					frm.reload_doc();
				});
			if (frm.doc.status === "Generated") {
				frappe.confirm(__("The shifts made by this roster are cancelled and made again. Continue?"), go);
			} else {
				go();
			}
		}).addClass("btn-primary");
		if (frm.doc.status === "Generated") {
			frm.add_custom_button(__("Shift Assignments"), () =>
				frappe.set_route("List", "Shift Assignment", { shifa_duty_roster: frm.doc.name })
			);
		}
	},
	department(frm) {
		if (!frm.doc.department || (frm.doc.employees || []).length) return;
		frappe.db
			.get_list("Employee", { filters: { department: frm.doc.department, status: "Active" }, fields: ["name"], limit: 200 })
			.then((rows) => {
				rows.forEach((row) => frm.add_child("employees", { employee: row.name }));
				frm.refresh_field("employees");
			});
	},
});
